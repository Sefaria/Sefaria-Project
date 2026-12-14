"""Turning segment HTML into STRING rows plus inline markup rows, through `text_model.markup`.

`StringBatch` collects strings for one unit, allocates their ids in one block, and COPYs `string`, `string_style`,
`string_footnote` and `string_marker`. A footnote body is a STRING of its own, written first and referenced by
`body_string_id` (recursively for notes inside notes). Parser flags (`ParsedString.all_flags()`) go to the problem
log with the flag code (`fallback_<reason>` for strings kept as `raw_html`, `unknown_*` for markup this environment
has that the parser does not know).
"""

from __future__ import annotations

from collections import Counter

from text_model.migration.base import Context

try:  # the markup package is a separate component; without it strings keep their HTML in raw_html
    from text_model.markup import EditionRules, parse

    MARKUP_AVAILABLE = True
except ImportError:  # pragma: no cover
    MARKUP_AVAILABLE = False
    EditionRules = None
    parse = None

STRING_COLUMNS = ["string_id", "plain_text", "dibbur_hamatchil", "raw_html"]
STYLE_COLUMNS = [
    "string_id",
    "char_start",
    "char_end",
    "position",
    "depth",
    "style",
    "html_attrs",
    "tag_raw",
    "html_attrs_raw",
    "is_unclosed",
]
FOOTNOTE_COLUMNS = ["string_id", "char_start", "position", "depth", "marker_label", "html_attrs_raw", "body_string_id"]
MARKER_COLUMNS = [
    "string_id",
    "char_start",
    "char_end",
    "position",
    "depth",
    "kind",
    "marker_data",
    "html_attrs_raw",
    "target_chunk_id",
    "target_anchor_id",
]
MAX_FLAG_ROWS_PER_CODE_PER_UNIT = 200


def strip_tags_plain(html: str) -> str:
    import html as _html
    import re

    return _html.unescape(re.sub(r"<[^>]*>", "", html))


class StringBatch:
    def __init__(self, ctx: Context, use_markup: bool = True):
        self.ctx = ctx
        self.use_markup = use_markup and MARKUP_AVAILABLE
        self.top: list = []  # (slot, parsed-or-html, reuse_id)
        self.flag_counts = Counter()
        self.flag_rows = Counter()
        self.stats = Counter()

    def add(
        self,
        html: str,
        *,
        candidate: bool = False,
        rules=None,
        key: str = "",
        reuse_id: int | None = None,
        dash: bool = False,
    ):
        """Queue one top-level string; returns a slot whose id is known after `write()` (`self.ids[slot]`).
        `dash`: the string may be split in the dash form (bucket D, `dh_candidates.DASH_DH_SPLIT`)."""
        if self.use_markup:
            parsed = None
            if dash:
                from text_model.migration.dh_candidates import dash_split

                parsed = dash_split(html, rules)
                if parsed is not None:
                    self.stats["dash_dh_splits"] += 1
                    if self.flag_rows["dash_dh_rendered_bold"] < 3:
                        self.flag_rows["dash_dh_rendered_bold"] += 1
                        self.ctx.problem(
                            "dash_dh_rendered_bold",
                            key,
                            {"source": html[:120]},
                            entity="string",
                            severity="info",
                        )
            if parsed is None:
                parsed = parse(html, is_commentary_candidate=candidate, edition_rules=rules)
            for f in parsed.all_flags():
                self.flag_counts[f.code] += 1
                if self.flag_rows[f.code] < MAX_FLAG_ROWS_PER_CODE_PER_UNIT:
                    self.flag_rows[f.code] += 1
                    self.ctx.problem(
                        f.code,
                        key,
                        f.detail or None,
                        entity="string",
                        severity="warning" if f.code.startswith("fallback_") else "info",
                    )
            if parsed.raw_html is not None:
                self.stats["raw_html_strings"] += 1
            if parsed.dibbur_hamatchil is not None:
                self.stats["dibbur_hamatchil_splits"] += 1
            if candidate:
                self.stats["dh_candidates"] += 1
            item = parsed
        else:
            item = html
        slot = len(self.top)
        self.top.append((item, reuse_id))
        return slot

    def write(self) -> dict[int, int]:
        """Allocate ids, COPY all rows; returns slot -> string_id for top-level strings."""
        ctx = self.ctx
        # count strings (top-level + footnote bodies, recursively) to allocate in one block
        need = 0
        reuse_ok = set()
        for item, reuse in self.top:
            if reuse is None or reuse in reuse_ok:
                need += 1
            else:
                reuse_ok.add(reuse)
            need += _count_bodies(item) if self.use_markup else 0
        fresh = iter(ctx.ids.allocate("string", need))
        reused = set()
        strings, styles, footnotes, markers = [], [], [], []
        slot_ids = {}

        def emit(parsed, sid):
            if parsed.raw_html is not None:
                strings.append((sid, parsed.plain_text, None, parsed.raw_html))
            else:
                strings.append((sid, parsed.plain_text, parsed.dibbur_hamatchil, None))
            for s in parsed.styles:
                styles.append(
                    (
                        sid,
                        s.char_start,
                        s.char_end,
                        s.position,
                        s.depth,
                        s.style,
                        s.html_attrs,
                        s.tag_raw,
                        s.html_attrs_raw,
                        s.is_unclosed,
                    )
                )
            for m in parsed.markers:
                markers.append(
                    (
                        sid,
                        m.char_start,
                        m.char_end,
                        m.position,
                        m.depth,
                        m.kind,
                        m.marker_data,
                        m.html_attrs_raw,
                        m.target_chunk_id,
                        m.target_anchor_id,
                    )
                )
            for f in parsed.footnotes:
                body_id = None
                if f.body is not None:
                    body_id = next(fresh)
                    emit(f.body, body_id)
                    self.stats["footnote_body_strings"] += 1
                footnotes.append((sid, f.char_start, f.position, f.depth, f.marker_label, f.html_attrs_raw, body_id))

        for slot, (item, reuse) in enumerate(self.top):
            if reuse is not None and reuse not in reused:
                sid = reuse
                reused.add(reuse)
            else:
                sid = next(fresh)
            slot_ids[slot] = sid
            if self.use_markup:
                emit(item, sid)
            else:
                strings.append((sid, strip_tags_plain(item), None, item))
        n = ctx.copy("string", STRING_COLUMNS, strings)
        n += ctx.copy("string_style", STYLE_COLUMNS, styles)
        n += ctx.copy("string_footnote", FOOTNOTE_COLUMNS, footnotes)
        n += ctx.copy("string_marker", MARKER_COLUMNS, markers)
        for code, c in self.flag_counts.items():
            ctx.stat(f"flag:{code}", c)
        for k, v in self.stats.items():
            ctx.stat(k, v)
        self.rows_written = n
        return slot_ids


def _count_bodies(parsed) -> int:
    n = 0
    for f in getattr(parsed, "footnotes", []):
        if f.body is not None:
            n += 1 + _count_bodies(f.body)
    return n


def delete_strings(ctx: Context, string_ids: list[int]):
    """Delete strings with their markup rows and, recursively, their footnote bodies."""
    ids = list(string_ids)
    while ids:
        bodies = [
            r[0]
            for r in ctx.execute(
                "SELECT body_string_id FROM string_footnote WHERE string_id = ANY(%s) AND body_string_id IS NOT NULL",
                (ids,),
            )
        ]
        for table in ("string_style", "string_footnote", "string_marker"):
            ctx.execute(f"DELETE FROM {table} WHERE string_id = ANY(%s)", (ids,))
        ctx.execute("DELETE FROM string WHERE string_id = ANY(%s)", (ids,))
        ids = bodies
