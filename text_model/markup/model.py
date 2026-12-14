"""Dataclasses returned by parse(). Row fields mirror the Postgres columns of string_style, string_footnote and
string_marker (schema-reference.md), minus the ids the loader assigns (string_id, the primary keys, and for
footnotes body_string_id, which is replaced by the parsed `body` string).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Flag:
    """Something the parser did not recognise or had to work around. Codes are stable."""

    code: str
    detail: str = ""


@dataclass
class StyleRow:
    char_start: int
    char_end: int
    position: int
    depth: int
    style: str
    html_attrs: dict[str, Any] | None = None
    tag_raw: str | None = None
    html_attrs_raw: str | None = None
    is_unclosed: bool = False


@dataclass
class FootnoteRow:
    char_start: int
    position: int
    depth: int
    marker_label: str | None = None
    html_attrs_raw: str | None = None
    # the loader stores this string and puts its id in body_string_id; None means a marker only (null body)
    body: ParsedString | None = None


@dataclass
class MarkerRow:
    char_start: int
    char_end: int
    position: int
    depth: int
    kind: str
    marker_data: dict[str, Any] | None = None
    html_attrs_raw: str | None = None
    target_chunk_id: int | None = None
    target_anchor_id: int | None = None


@dataclass
class EditionRules:
    """The dibbur hamatchil separator pair in force for one (edition, work); None means the library default.

    The ONE resolution order (owner ruling 2026-11-26, the form is per book inside an edition): the EDITION_WORK
    override when set, else the EDITION's pair, else the library default. Build it with `for_work` and read it with
    `resolve_dh_pair`; the loader's split, `render` and the round-trip check all go through these two."""

    dibbur_hamatchil_close: str | None = None
    dibbur_hamatchil_separator: str | None = None

    @classmethod
    def for_work(cls, edition_close, edition_separator, work_close=None, work_separator=None) -> EditionRules:
        """Override (EDITION_WORK, both columns set together) first, then the edition's columns."""
        if work_separator is not None or work_close is not None:
            return cls(work_close, work_separator)
        return cls(edition_close, edition_separator)


def resolve_dh_pair(rules) -> tuple[str, str]:
    """(close, separator) of `rules` (an EditionRules or any object with the two attributes, or None) with the library
    default filled in: the last step of the resolution order."""
    from .constants import DEFAULT_DH_CLOSE, DEFAULT_DH_SEPARATOR

    close = getattr(rules, "dibbur_hamatchil_close", None)
    sep = getattr(rules, "dibbur_hamatchil_separator", None)
    return (DEFAULT_DH_CLOSE if close is None else close, DEFAULT_DH_SEPARATOR if sep is None else sep)


@dataclass
class ParsedString:
    plain_text: str
    dibbur_hamatchil: str | None = None
    # the pair used when dibbur_hamatchil is set (resolved, never None then); not stored per string
    dh_close: str | None = None
    dh_separator: str | None = None
    styles: list[StyleRow] = field(default_factory=list)
    footnotes: list[FootnoteRow] = field(default_factory=list)
    markers: list[MarkerRow] = field(default_factory=list)
    raw_html: str | None = None
    raw_html_reason: str | None = None
    flags: list[Flag] = field(default_factory=list)

    def all_flags(self) -> list[Flag]:
        """Own flags plus those of footnote bodies, recursively."""
        out = list(self.flags)
        for fn in self.footnotes:
            if fn.body is not None:
                out.extend(fn.body.all_flags())
        return out
