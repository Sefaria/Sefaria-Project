"""Hand-written tokenizer/parser: stored segment HTML -> plain text + stand-off rows.

Conventions (see the report in docs/text-data-model/reports/markup_census.md):
* Offsets are Python code points into `plain_text` (what Postgres `substr`/`length` count for UTF8 text).
* `position` is one counter per string shared by styles, footnotes and markers, assigned in document (opening) order.
  `depth` is the number of enclosing open elements. Together they make the rebuild unambiguous.
* Canonical attribute text is names sorted alphabetically, double quotes; any other source form is kept in
  `html_attrs_raw`.
"""

from __future__ import annotations

import html as _html
import json
import re

from .constants import (
    DEFAULT_DH_CLOSE,
    DEFAULT_DH_SEPARATOR,
    KNOWN_ATTRIBUTES,
    KNOWN_CLASS_TOKENS,
    KNOWN_ENTITIES,
    KNOWN_TAGS,
)
from .model import Flag, FootnoteRow, MarkerRow, ParsedString, StyleRow, resolve_dh_pair
from .renderer import (
    MARKER_ATTRS,
    STYLE_TAG,
    VOID_STYLES,
    canonical_marker_attrs,
    canonical_style_attrs,
    esc,
    render,
)

_TAG_RE = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
_ATTR_RE = re.compile(r"\s+([^\s\"'<>/=]+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'<>=`]+)))?")
_SPECIAL_RE = re.compile(r"[&<>]")
_ENTITY_RE = re.compile(r"&(?:#[0-9]{1,8}|#[xX][0-9a-fA-F]{1,8}|[A-Za-z][A-Za-z0-9]{0,31});")
_CANON_ENTITY_RE = re.compile(r"&(amp|lt|gt);")
_CANON_MAP = {"amp": "&", "lt": "<", "gt": ">"}
_CHAR_ENTITY = {"&amp;": "&", "&lt;": "<", "&gt;": ">"}
_STRIP_TAGS_RE = re.compile(r"<[^>]*>")

_PLAIN_TAGS = {
    "b": "bold",
    "strong": "bold",
    "em": "italic",
    "u": "underline",
    "small": "small",
    "big": "big",
    "sub": "subscript",
}
_FOOTNOTE_LIKE_RE = re.compile(r"foot|note", re.IGNORECASE)
_CITATION_ATTRS = {v: k for k, v in MARKER_ATTRS["citation"].items()}


class _Fallback(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail


def _decode_canonical(src: str) -> str | None:
    """Decode text whose only entities are the canonical &amp; &lt; &gt;; None when the source form is not canonical."""
    if "&" not in src and "<" not in src and ">" not in src:
        return src
    if "<" in src or ">" in src:
        return None
    out = _CANON_ENTITY_RE.sub(lambda m: _CANON_MAP[m.group(1)], src)
    return out if esc(out) == src else None


def _parse_attrs(text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    pos = 0
    while True:
        m = _ATTR_RE.match(text, pos)
        if not m:
            break
        name = m.group(1).lower()
        value = m.group(2)
        if value is None:
            value = m.group(3)
        if value is None:
            value = m.group(4)
        if value is None:
            raise _Fallback("unknown_attribute", f"valueless attribute {name}")
        if name in attrs:
            raise _Fallback("unknown_attribute", f"duplicate attribute {name}")
        attrs[name] = _html.unescape(value) if "&" in value else value
        pos = m.end()
    if text[pos:].strip() not in ("", "/"):
        raise _Fallback("bad_attributes", text[:80])
    return attrs


class _State:
    __slots__ = ("flags", "markers", "parts", "pos", "counter", "stack", "styles", "footnotes")

    def __init__(self, flags: list[Flag]):
        self.flags = flags
        self.parts: list[str] = []
        self.pos = 0
        self.counter = 0
        self.stack: list = []
        self.styles: list[StyleRow] = []
        self.footnotes: list[FootnoteRow] = []
        self.markers: list[MarkerRow] = []

    def next_position(self) -> int:
        self.counter += 1
        return self.counter - 1


def _add_text(st: _State, src: str) -> None:
    if not src:
        return
    if _SPECIAL_RE.search(src) is None:
        st.parts.append(src)
        st.pos += len(src)
        return
    i = 0
    n = len(src)
    while i < n:
        m = _SPECIAL_RE.search(src, i)
        if m is None:
            chunk = src[i:]
            st.parts.append(chunk)
            st.pos += len(chunk)
            break
        j = m.start()
        if j > i:
            chunk = src[i:j]
            st.parts.append(chunk)
            st.pos += len(chunk)
        ch = src[j]
        decoded = None
        raw = None
        if ch == "&":
            em = _ENTITY_RE.match(src, j)
            if em:
                tok = em.group(0)
                if tok in _CHAR_ENTITY:
                    st.parts.append(_CHAR_ENTITY[tok])
                    st.pos += 1
                    i = em.end()
                    continue
                dec = _html.unescape(tok)
                if dec != tok:
                    decoded, raw = dec, tok
                    if tok not in KNOWN_ENTITIES:
                        st.flags.append(Flag("unknown_entity_decoded", tok))
                    i = em.end()
                else:
                    st.flags.append(Flag("unknown_entity", tok))
            if decoded is None:
                decoded, raw = "&", "&"
                i = j + 1
        elif ch == ">":
            decoded, raw = ">", ">"
            i = j + 1
        else:  # a "<" that did not tokenise as a tag
            nxt = src[j + 1] if j + 1 < n else ""
            if nxt.isalpha() or nxt in ("/", "!", "?"):
                raise _Fallback("malformed_tag", src[j : j + 40])
            decoded, raw = "<", "<"
            i = j + 1
        start = st.pos
        st.parts.append(decoded)
        st.pos += len(decoded)
        st.styles.append(
            StyleRow(
                char_start=start,
                char_end=st.pos,
                position=st.next_position(),
                depth=len(st.stack),
                style="raw_run",
                html_attrs_raw=raw,
            )
        )


def _tokenize(html: str):
    return [(m.start(), m.end(), m.group(1) == "/", m.group(2), m.group(3)) for m in _TAG_RE.finditer(html)]


def _check_classes(st: _State, value: str) -> None:
    for token in value.split():
        if token not in KNOWN_CLASS_TOKENS:
            st.flags.append(Flag("unknown_class", token))


def _check_attr_names(st: _State, lname: str, attrs: dict[str, str]) -> None:
    allowed = KNOWN_ATTRIBUTES.get(lname, frozenset())
    for name in attrs:
        if name not in allowed:
            st.flags.append(Flag("unknown_attribute", f"{lname}@{name}"))
            raise _Fallback("unknown_attribute", f"{lname}@{name}")


def _style_row(st: _State, style: str, name_src: str, attrs_text: str, html_attrs, depth_extra: int = 0) -> StyleRow:
    canonical_tag = STYLE_TAG[style]
    canon = canonical_style_attrs(style, html_attrs)
    return StyleRow(
        char_start=st.pos,
        char_end=st.pos,
        position=st.next_position(),
        depth=len(st.stack),
        style=style,
        html_attrs=html_attrs,
        tag_raw=None if name_src == canonical_tag else name_src,
        html_attrs_raw=None if attrs_text == canon else attrs_text,
    )


def _open_element(st: _State, name_src: str, attrs_text: str) -> None:
    """Handle an opening tag that is not a footnote part: push a row, or emit a point row for void tags."""
    lname = name_src.lower()
    if lname not in KNOWN_TAGS:
        st.flags.append(Flag("unknown_tag", name_src))
        raise _Fallback("unknown_tag", name_src)
    attrs = _parse_attrs(attrs_text)
    names = set(attrs)
    style = None
    html_attrs = None
    marker_kind = None
    if lname == "br":
        if attrs:
            _check_attr_names(st, lname, attrs)
        style = "line_break"
    elif lname == "img":
        _check_attr_names(st, lname, attrs)
        style, html_attrs = "image", dict(attrs) or None
    elif lname in _PLAIN_TAGS:
        if attrs:
            st.flags.append(Flag("unknown_attribute", f"{lname}@{sorted(attrs)[0]}"))
            raise _Fallback("unknown_attribute", f"{lname}@{sorted(attrs)[0]}")
        style = _PLAIN_TAGS[lname]
    else:
        _check_attr_names(st, lname, attrs)
        cls = attrs.get("class")
        if lname == "i":
            if not attrs:
                style = "italic"
            elif names == {"class"}:
                if cls == "instruction":
                    style = "instruction"
                else:
                    style, html_attrs = _generic_class(st, lname, cls)
            elif names == {"dir"}:
                style, html_attrs = "direction", {"dir": attrs["dir"]}
            elif "data-commentator" in names and names <= {"data-commentator", "data-order", "data-label"}:
                marker_kind = "commentator"
            elif names == {"data-overlay", "data-value"}:
                marker_kind = "page_break"
            else:
                raise _Fallback("unsupported_attribute_combination", f"i {sorted(names)}")
        elif lname == "sup":
            if not attrs:
                style = "superscript"
            elif names == {"class"}:
                style, html_attrs = _generic_class(st, lname, cls)
            else:
                raise _Fallback("unsupported_attribute_combination", f"sup {sorted(names)}")
        elif lname == "span":
            if not attrs:
                style = "css_class"
            elif names == {"class"}:
                if cls == "poetry indentAll":
                    style = "poetry_indent"
                elif cls == "poetry indentAllDouble":
                    style = "poetry_indent_double"
                elif cls == "it-text":
                    style = "it_text"
                else:
                    style, html_attrs = _generic_class(st, lname, cls)
            elif names == {"dir"}:
                style, html_attrs = "direction", {"dir": attrs["dir"]}
            else:
                raise _Fallback("unsupported_attribute_combination", f"span {sorted(names)}")
        else:  # a
            if "data-ref" in names:
                marker_kind = "citation"
            elif names == {"dir"}:
                style, html_attrs = "direction", {"dir": attrs["dir"]}
            elif names == {"class"}:
                style, html_attrs = _generic_class(st, lname, cls)
            elif not names:
                style = "css_class"  # a bare <a>, like a bare <span>
            else:
                raise _Fallback("unsupported_attribute_combination", f"a {sorted(names)}")
    if marker_kind is not None:
        if name_src != lname:
            raise _Fallback("marker_tag_case", name_src)
        if marker_kind == "citation" and "class" in attrs:
            _check_classes(st, attrs["class"])
        keys = {v: k for k, v in MARKER_ATTRS[marker_kind].items()}
        data = {keys[a]: v for a, v in attrs.items()}
        canon = canonical_marker_attrs(marker_kind, data)
        st.markers.append(
            MarkerRow(
                char_start=st.pos,
                char_end=st.pos,
                position=st.next_position(),
                depth=len(st.stack),
                kind=marker_kind,
                marker_data=data,
                html_attrs_raw=None if attrs_text == canon else attrs_text,
            )
        )
        st.stack.append((st.markers[-1], name_src))
        return
    row = _style_row(st, style, name_src, attrs_text, html_attrs)
    st.styles.append(row)
    if style not in VOID_STYLES:
        st.stack.append((row, name_src))


def _generic_class(st: _State, lname: str, cls: str):
    if cls is None or cls.strip() == "":
        raise _Fallback("empty_class", lname)
    if lname in ("i", "sup") and _FOOTNOTE_LIKE_RE.search(cls):
        raise _Fallback("footnote_variant", f"{lname} class={cls!r}")
    _check_classes(st, cls)
    return "css_class", {"class": cls}


def _find_note_end(html: str, toks: list, j: int) -> int:
    """Index of the token closing the <i> opened at toks[j], counting nested i tags."""
    depth = 0
    for k in range(j, len(toks)):
        _, _, closing, name, _ = toks[k]
        if name.lower() == "i":
            depth += -1 if closing else 1
            if depth == 0:
                return k
    raise _Fallback("unclosed_footnote", "")


def _footnote_attr_raw(parts: dict) -> str | None:
    return json.dumps(parts, ensure_ascii=False, sort_keys=True) if parts else None


def _parse_markup(html: str, flags: list[Flag]) -> _State:
    st = _State(flags)
    toks = _tokenize(html)
    prev = 0
    k = 0
    n = len(toks)
    while k < n:
        start, end, closing, name_src, attrs_text = toks[k]
        if start > prev:
            _add_text(st, html[prev:start])
        prev = end
        if closing:
            if attrs_text:
                raise _Fallback("nonstandard_close_tag", html[start:end])
            if not st.stack:
                raise _Fallback("stray_close_tag", html[start:end])
            row, open_name = st.stack[-1]
            if open_name != name_src:
                if any(o == name_src for _, o in st.stack):
                    raise _Fallback("misnested_close_tag", html[start:end])
                raise _Fallback("stray_close_tag", html[start:end])
            st.stack.pop()
            row.char_end = st.pos
            k += 1
            continue
        # footnote parts
        if name_src == "sup" or name_src == "i":
            attrs = _quick_class(attrs_text)
            if name_src == "sup" and attrs in ("footnote-marker", "endFootnote"):
                k, prev = _footnote(st, html, toks, k, attrs)
                continue
            if name_src == "i" and attrs == "footnote":
                k, prev = _footnote(st, html, toks, k, None)
                continue
        _open_element(st, name_src, attrs_text)
        k += 1
    if prev < len(html):
        _add_text(st, html[prev:])
    for row, _ in st.stack:
        row.char_end = st.pos
        if isinstance(row, StyleRow):
            row.is_unclosed = True
            flags.append(Flag("unclosed_tag", row.style))
        else:
            raise _Fallback("unclosed_marker", row.kind)
    return st


_CLASS_ONLY_RE = re.compile(r"""^\s+class\s*=\s*(?:"([^"]*)"|'([^']*)')\s*$""", re.IGNORECASE)


def _quick_class(attrs_text: str) -> str | None:
    """The class value when the attributes are exactly one class attribute, else None."""
    m = _CLASS_ONLY_RE.match(attrs_text)
    if not m:
        return None
    return m.group(1) if m.group(1) is not None else m.group(2)


def _footnote(st: _State, html: str, toks: list, k: int, sup_class: str | None):
    """Consume a footnote marker (sup), a marker plus body, or a body only. Returns (next token index, next text pos)."""
    start, end, _, _, attrs_text = toks[k]
    raw_parts: dict = {}
    label = None
    body_src = None
    position = st.next_position()
    depth = len(st.stack)
    char_start = st.pos
    end_raw = None
    nxt = k + 1
    last_end = end
    if sup_class is not None:
        if nxt >= len(toks) or not toks[nxt][2] or toks[nxt][3] != "sup" or toks[nxt][4]:
            raise _Fallback("footnote_label_markup", html[start : start + 60])
        label_src = html[end : toks[nxt][0]]
        label = _decode_canonical(label_src)
        if label is None:
            raise _Fallback("footnote_label_entities", label_src[:60])
        last_end = toks[nxt][1]
        if sup_class == "endFootnote":
            end_raw = attrs_text
        elif attrs_text != ' class="footnote-marker"':
            raw_parts["sup"] = attrs_text
        nxt += 1
        # adjacent body?
        if (
            nxt < len(toks)
            and toks[nxt][0] == last_end
            and not toks[nxt][2]
            and toks[nxt][3] == "i"
            and _quick_class(toks[nxt][4]) == "footnote"
            and sup_class == "footnote-marker"
        ):
            j = nxt
        else:
            j = None
    else:
        j = k
    close_idx = k + (1 if sup_class is not None else 0)
    if j is not None:
        bs, be, _, _, battrs = toks[j]
        ci = _find_note_end(html, toks, j)
        if html[toks[ci][0] : toks[ci][1]] != "</i>":
            raise _Fallback("nonstandard_close_tag", html[toks[ci][0] : toks[ci][1]])
        if battrs != ' class="footnote"':
            raw_parts["i"] = battrs
        body_src = html[be : toks[ci][0]]
        last_end = toks[ci][1]
        close_idx = ci
    body = _parse_string(body_src, flags_owner=None) if body_src is not None else None
    st.footnotes.append(
        FootnoteRow(
            char_start=char_start,
            position=position,
            depth=depth,
            marker_label=label,
            html_attrs_raw=end_raw if end_raw is not None else _footnote_attr_raw(raw_parts),
            body=body,
        )
    )
    return close_idx + 1, last_end


def _fallback_string(html: str, reason: str, detail: str, flags: list[Flag]) -> ParsedString:
    plain = _html.unescape(_STRIP_TAGS_RE.sub("", html))
    flags = [*flags, Flag("fallback_" + reason, detail)]
    return ParsedString(plain_text=plain, raw_html=html, raw_html_reason=reason, flags=flags)


def _from_state(st: _State, flags: list[Flag]) -> ParsedString:
    return ParsedString(
        plain_text="".join(st.parts),
        styles=st.styles,
        footnotes=st.footnotes,
        markers=st.markers,
        flags=flags,
    )


def _dh_split(html: str, close: str, sep: str, flags: list[Flag]) -> ParsedString | None:
    i = html.find("</b>", 3)
    if i < 0:
        return None
    inner = html[3:i]
    if "<" in inner:
        return None
    close_html = esc(close)
    if close_html:
        if not inner.endswith(close_html):
            return None
        dh_src = inner[: len(inner) - len(close_html)]
    else:
        dh_src = inner
    if not dh_src:
        return None
    dh = _decode_canonical(dh_src)
    if dh is None:
        return None
    after = html[i + 4 :]
    if not after.startswith(sep):
        return None
    body_html = after[len(sep) :]
    body_flags: list[Flag] = []
    try:
        if _needs_markup_parse(body_html):
            st = _parse_markup(body_html, body_flags)
            parsed = _from_state(st, body_flags)
        else:
            parsed = ParsedString(plain_text=body_html)
    except _Fallback:
        return None
    parsed.dibbur_hamatchil = dh
    parsed.dh_close = close
    parsed.dh_separator = sep
    parsed.flags = flags + body_flags
    return parsed


def _needs_markup_parse(html: str) -> bool:
    return "<" in html or "&" in html or ">" in html


def _parse_string(html: str, flags_owner=None, *, split: tuple[str, str] | None = None) -> ParsedString:
    """Parse one string without ever raising; verifies the round trip."""
    flags: list[Flag] = []
    try:
        if split is not None and html.startswith("<b>"):
            res = _dh_split(html, split[0], split[1], flags)
            if res is not None and render(res) == html:
                return res
            flags = []
        if not _needs_markup_parse(html):
            return ParsedString(plain_text=html)
        st = _parse_markup(html, flags)
        res = _from_state(st, flags)
        if render(res) != html:
            return _fallback_string(html, "roundtrip_mismatch", "", flags)
        return res
    except _Fallback as exc:
        return _fallback_string(html, exc.reason, exc.detail, flags)
    except Exception as exc:  # never raise: the loader must keep going
        return _fallback_string(html, "parser_error", f"{type(exc).__name__}: {exc}", flags)


def parse(html: str, *, is_commentary_candidate: bool = False, edition_rules=None) -> ParsedString:
    """Split stored HTML into plain text plus markup rows. Never raises; `render(parse(s)) == s` always holds.

    `is_commentary_candidate` is True for strings under a node with `is_segment_level_dibbur_hamatchil`; only those are
    considered for the dibbur hamatchil split. `edition_rules` (an object with `dibbur_hamatchil_close` and
    `dibbur_hamatchil_separator`, either may be None for the library default) gives the separator pair.
    """
    if not isinstance(html, str):
        return _fallback_string(str(html), "parser_error", f"not a str: {type(html).__name__}", [])
    try:
        split = None
        if is_commentary_candidate:
            split = resolve_dh_pair(edition_rules)
        return _parse_string(html, split=split)
    except Exception as exc:
        return _fallback_string(str(html), "parser_error", f"{type(exc).__name__}: {exc}", [])


_DH_PAIR_RE = re.compile(r"[.,:;]?\s*$")


def dh_pair(html: str) -> tuple[str, str] | None:
    """The (close, separator) pair a bold-start string would use, or None if it cannot be a split candidate.

    close = an optional one of . , : ; followed by whitespace, at the end of the bold run; separator = the text after
    `</b>` up to the first character that is not whitespace or ., :, ; or a tag start (a `<br>` is kept whole). Used to
    find an edition's dominant pair.
    """
    if not html.startswith("<b>"):
        return None
    i = html.find("</b>", 3)
    if i < 0:
        return None
    inner = html[3:i]
    if "<" in inner or not inner.strip():
        return None
    m = _DH_PAIR_RE.search(inner)
    close_html = m.group(0)
    if close_html == inner:
        return None
    after = html[i + 4 :]
    m2 = re.match(r"(?:<br\s*/?>)?[ \t\n ]*(?:[-–—]{1,2}[ \t\n]*)?|\.[ ]*", after)
    sep = m2.group(0) if m2 else ""
    return (_html.unescape(close_html), sep)
