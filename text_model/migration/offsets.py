"""Ref-topic link offsets: HTML offsets -> plain-text offsets (Decided item 46).

`charLevelData.startChar`/`endChar` count characters of the segment string including its HTML tags and entities (they
come from a regex run on the raw string). `RESOURCE_TARGET.start_offset`/`end_offset` count characters of
`STRING.plain_text`. The conversion does not re-implement the parser's rules (entities, footnote bodies, markers):
it puts a sentinel character at each offset of the raw HTML, runs the real `text_model.markup.parse` on the result and
reads the sentinels' positions in the plain text it returns. The check that makes this safe: the plain text with the
sentinels removed must equal the stored `STRING.plain_text`.

Statuses of `convert_offsets`:
  ok                    both offsets converted
  bad_offsets           not integers, negative, or start > end
  out_of_range          an offset is beyond the string (the string was shortened after the link was written)
  inside_markup         an offset falls inside a tag or an entity
  in_dibbur_hamatchil   an offset falls in the bold dibbur hamatchil that `STRING` keeps in its own column
  in_footnote           an offset falls in a footnote marker or body (kept in other STRING rows)
  mismatch              the sentinel run did not reproduce the stored plain text (conversion not reliable)
"""

from __future__ import annotations

import html as _html
import re
from dataclasses import dataclass

from text_model.markup import parse
from text_model.markup.parser import _ENTITY_RE

SENT_START = ""
SENT_END = ""
_TAGS_RE = re.compile(r"<[^>]*>")


@dataclass
class OffsetResult:
    status: str
    plain_start: int | None = None
    plain_end: int | None = None


def strip_tags_plain(html: str) -> str:
    return _html.unescape(_TAGS_RE.sub("", html))


def inside_markup(html: str, p: int) -> bool:
    """True when position p (between characters) lies inside a tag or an entity of `html`."""
    lt = html.rfind("<", 0, p)
    if lt > html.rfind(">", 0, p):
        return True
    amp = html.rfind("&", max(0, p - 34), p)
    if amp >= 0:
        m = _ENTITY_RE.match(html, amp)
        if m and m.end() > p:
            return True
    return False


def convert_offsets(html: str, stored_plain: str, dh_prefix_len: int, start, end) -> OffsetResult:
    """Convert raw-HTML offsets [start, end) of `html` to offsets into `stored_plain`.

    `dh_prefix_len` is the length in `html` of the dibbur hamatchil prefix (`<b>dh close</b>separator`) that the
    string keeps outside `plain_text` (0 when the string is not split)."""
    if (
        isinstance(start, bool)
        or isinstance(end, bool)
        or not isinstance(start, int)
        or not isinstance(end, int)
        or start < 0
        or end < start
    ):
        return OffsetResult("bad_offsets")
    if end > len(html):
        return OffsetResult("out_of_range")
    if dh_prefix_len and start < dh_prefix_len:
        return OffsetResult("in_dibbur_hamatchil")
    if SENT_START in html or SENT_END in html:
        return OffsetResult("mismatch")
    if inside_markup(html, start) or inside_markup(html, end):
        return OffsetResult("inside_markup")
    body = html[dh_prefix_len:]
    s, e = start - dh_prefix_len, end - dh_prefix_len
    parsed = parse(body[:s] + SENT_START + body[s:e] + SENT_END + body[e:])
    plain = parsed.plain_text
    if SENT_START not in plain or SENT_END not in plain:
        return OffsetResult("in_footnote")
    i1 = plain.index(SENT_START)
    i2 = plain.index(SENT_END) - 1
    if plain.replace(SENT_START, "").replace(SENT_END, "") != stored_plain or i2 < i1:
        return OffsetResult("mismatch")
    return OffsetResult("ok", i1, i2)


def html_to_plain_map(html: str, stored_plain: str, dh_prefix_len: int) -> dict[int, int]:
    """{html position: plain offset} for every position of `html` where a conversion is defined (not inside a tag, an
    entity, a footnote or the dibbur hamatchil prefix). One parse per position: meant for checks and tests, not for the
    hot path."""
    out = {}
    for q in range(dh_prefix_len, len(html) + 1):
        r = convert_offsets(html, stored_plain, dh_prefix_len, q, q)
        if r.status == "ok":
            out[q] = r.plain_start
    return out


def plain_to_html_offsets(html: str, stored_plain: str, dh_prefix_len: int, plain_start: int, plain_end: int):
    """The inverse conversion the API needs when it serves `charLevelData`: HTML offsets for plain-text offsets.
    Several HTML positions can have the same plain offset (around tags); the canonical choice is the one a regex over
    the raw string would produce for a match that contains no tags at its edges: the start just before the first
    character (after opening tags), the end just after the last one (before closing tags). Returns None when a
    position cannot be found."""
    m = html_to_plain_map(html, stored_plain, dh_prefix_len)
    starts = [q for q, p in m.items() if p == plain_start]
    ends = [q for q, p in m.items() if p == plain_end]
    if not starts or not ends:
        return None
    return max(starts), min(q for q in ends if q >= max(starts)) if any(q >= max(starts) for q in ends) else min(ends)
