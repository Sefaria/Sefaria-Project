"""Rebuild the stored HTML from a ParsedString."""

from __future__ import annotations

import json

from .model import EditionRules, FootnoteRow, ParsedString, resolve_dh_pair

STYLE_TAG = {
    "bold": "b",
    "italic": "i",
    "small": "small",
    "big": "big",
    "underline": "u",
    "superscript": "sup",
    "subscript": "sub",
    "line_break": "br",
    "image": "img",
    "direction": "span",
    "poetry_indent": "span",
    "poetry_indent_double": "span",
    "it_text": "span",
    "instruction": "i",
    "css_class": "span",
}
STYLE_FIXED_CLASS = {
    "poetry_indent": "poetry indentAll",
    "poetry_indent_double": "poetry indentAllDouble",
    "it_text": "it-text",
    "instruction": "instruction",
}
MARKER_TAG = {"commentator": "i", "page_break": "i", "citation": "a"}
# marker_data key -> source attribute name
MARKER_ATTRS = {
    "commentator": {"commentator": "data-commentator", "order": "data-order", "label": "data-label"},
    "page_break": {"overlay": "data-overlay", "value": "data-value"},
    "citation": {
        "class": "class",
        "href": "href",
        "ref": "data-ref",
        "ven": "data-ven",
        "vhe": "data-vhe",
        "scroll_link": "data-scroll-link",
        "dir": "dir",
    },
}
VOID_STYLES = frozenset({"line_break", "image"})


def esc(text: str) -> str:
    """Canonical text encoding: only & < > are escaped."""
    if "&" in text:
        text = text.replace("&", "&amp;")
    if "<" in text:
        text = text.replace("<", "&lt;")
    if ">" in text:
        text = text.replace(">", "&gt;")
    return text


def esc_attr(value: str) -> str:
    return value.replace("&", "&amp;").replace('"', "&quot;")


def attrs_text(pairs: dict[str, str]) -> str:
    """Canonical attribute text: names sorted (the sanitiser emits them alphabetically), double quotes."""
    return "".join(f' {name}="{esc_attr(pairs[name])}"' for name in sorted(pairs))


def canonical_style_attrs(style: str, html_attrs: dict | None) -> str:
    if style in STYLE_FIXED_CLASS:
        return f' class="{STYLE_FIXED_CLASS[style]}"'
    if style in ("direction", "css_class", "image") and html_attrs:
        return attrs_text(html_attrs)
    return ""


def canonical_marker_attrs(kind: str, marker_data: dict | None) -> str:
    if not marker_data:
        return ""
    names = MARKER_ATTRS[kind]
    return attrs_text({names[k]: v for k, v in marker_data.items()})


def _open_style(row) -> str:
    name = row.tag_raw or STYLE_TAG[row.style]
    attrs = row.html_attrs_raw if row.html_attrs_raw is not None else canonical_style_attrs(row.style, row.html_attrs)
    return f"<{name}{attrs}>"


def _footnote_html(row: FootnoteRow) -> str:
    raw = row.html_attrs_raw
    sup_attrs = ' class="footnote-marker"'
    i_attrs = ' class="footnote"'
    end_footnote = False
    if raw is not None:
        if raw.startswith("{"):
            parts = json.loads(raw)
            sup_attrs = parts.get("sup", sup_attrs)
            i_attrs = parts.get("i", i_attrs)
        else:
            sup_attrs = raw
            end_footnote = True
    html = ""
    if row.marker_label is not None:
        html = f"<sup{sup_attrs}>{esc(row.marker_label)}</sup>"
    if row.body is not None and not end_footnote:
        html += f"<i{i_attrs}>{render(row.body)}</i>"
    return html


def _render_body(parsed: ParsedString) -> str:
    plain = parsed.plain_text
    items = parsed.styles + parsed.footnotes + parsed.markers
    if not items:
        return esc(plain)
    items.sort(key=lambda r: r.position)
    out: list[str] = []
    stack: list = []
    cur = 0

    def close_top() -> None:
        nonlocal cur
        row = stack.pop()
        if row.char_end > cur:
            out.append(esc(plain[cur : row.char_end]))
            cur = row.char_end
        if not getattr(row, "is_unclosed", False):
            if hasattr(row, "style"):
                name = row.tag_raw or STYLE_TAG[row.style]
            else:
                name = MARKER_TAG[row.kind]
            out.append(f"</{name}>")

    for row in items:
        while len(stack) > row.depth:
            close_top()
        if row.char_start > cur:
            out.append(esc(plain[cur : row.char_start]))
            cur = row.char_start
        if isinstance(row, FootnoteRow):
            out.append(_footnote_html(row))
        elif hasattr(row, "style"):
            if row.style == "raw_run":
                out.append(row.html_attrs_raw)
                cur = row.char_end
            elif row.style in VOID_STYLES:
                out.append(_open_style(row))
            else:
                out.append(_open_style(row))
                stack.append(row)
        else:
            attrs = (
                row.html_attrs_raw
                if row.html_attrs_raw is not None
                else canonical_marker_attrs(row.kind, row.marker_data)
            )
            out.append(f"<{MARKER_TAG[row.kind]}{attrs}>")
            stack.append(row)
    while stack:
        close_top()
    if cur < len(plain):
        out.append(esc(plain[cur:]))
    return "".join(out)


def render(parsed: ParsedString, *, edition_rules=None) -> str:
    """Rebuild the HTML. A split string's pair is not stored per string: `edition_rules` (the EditionRules of the
    string's (edition, work), see `EditionRules.for_work`) gives it, resolved by `resolve_dh_pair`. Without rules the
    pair the parser put on `parsed` is used (a freshly parsed string), else the library default."""
    if parsed.raw_html is not None:
        return parsed.raw_html
    body = _render_body(parsed)
    if parsed.dibbur_hamatchil is None:
        return body
    if edition_rules is not None:
        close, sep = resolve_dh_pair(edition_rules)
    else:
        close, sep = resolve_dh_pair(EditionRules(parsed.dh_close, parsed.dh_separator))
    return f"<b>{esc(parsed.dibbur_hamatchil)}{esc(close)}</b>{sep}{body}"
