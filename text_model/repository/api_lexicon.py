"""Reads of the lexicon endpoint of `/api/tm/` (text_model/api/lexicon.py; contract: docs/text-data-model/new-apis.md).

A word lookup reads Postgres only: WORD_FORM (a form as written in a text, its consonants, the chunks it is attested
in), WORD_FORM_LOOKUP (the entries a form is a form of, the primary ones marked), LEXICON_ENTRY and LEXICON (loader
`text_model.migration.word_forms`).

* `prefix_place`: where "attested at this ref" looks, from the ref (`Ref` and the in-memory schema) and ONE statement
  naming its node (two for a dictionary ref, whose entry is looked up first);
* `entries`: the forms of the spellings, narrowed to those attested at the ref when any is, and the entries they name
  with their lexicons, in the old order: ONE statement.

The old lookup made one MongoDB query per spelling tried (and another when no form was attested at the ref), then
read the entries, their neighbouring headwords and one lexicon per entry (5 to 22 statements on Postgres).
"""

from __future__ import annotations

from dataclasses import dataclass

# What the reader reads of a stored entry besides its headword (reader-next `LexiconEntryData`): the entry body and
# the fields beside it. Everything else stored (`refs`, `quotes`, `strong_number`, `GK`, `page_num` ...) is not sent.
ENTRY_FIELDS = (
    "content",
    "alt_headwords",
    "language_code",
    "language_reference",
    "notes",
    "derivatives",
    "peculiar",
    "all_cited",
    "ordinal",
    "occurrence",
    "occurrences",
    "brackets",
    "headword_suffix",
)

# A number written in decimal digits is a prefix of the numbers that extend it (`1` of `10`..`19`, `100`..`199` ...).
# Up to this many digits more: no section has 10,000,000 segments.
EXTRA_DIGITS = 6


@dataclass(frozen=True)
class Place:
    """The chunks whose ref starts with a given ref: address intervals [lo, hi] on one node."""

    node_id: int
    intervals: tuple  # ((lo address, hi address), ...)


def prefix_place(oref, resolver) -> Place | None:
    """Where the old "attested at this ref" looked, `refs: {$regex: "^<normal ref>"}` over a form's stored refs: the
    chunks whose segment ref starts with the ref's normal form. For a segment or a section whose last number is
    written in decimal digits, that is the ref itself and the refs whose last number extends it (`Genesis 1:1` also
    finds `Genesis 1:10`..`1:19`, `Berakhot 2a:1` finds `2a:10`..`2a:19`, as before); otherwise the ref itself.
    None when nothing is looked for: a ref whose node is not in the tables, a range, a whole node (see new-apis.md,
    Lexicon differences; the reader sends a segment).

    1 statement (the node, through `AddressResolver`), 2 for a dictionary ref (its entry's position)."""
    from text_model.repository.addresses import SECTION, SEGMENT

    base = resolver._request(oref)
    if base.reason is not None or base.kind not in (SEGMENT, SECTION):
        return None
    resolver._find_nodes([base])
    if base.reason is None and base.headword is not None:
        resolver._dictionary_bounds([base])
    if base.reason is not None or base.lo is None:
        return None
    intervals = [(tuple(base.lo), tuple(base.hi))]
    if base.headword is not None:  # a dictionary entry's segments: (entry position, segment number)
        number, level_type = base.seg_lo, "Integer"
    else:
        number = oref.sections[-1]
        types = getattr(oref.index_node, "addressTypes", None) or []
        level_type = types[len(oref.sections) - 1] if len(types) >= len(oref.sections) else "Integer"
    if number is not None and _decimal(level_type, number):
        offset = base.lo[-1] - number  # the level's displayed numbers (index_offsets_by_depth) less the written ones
        head, tail = tuple(base.lo[:-1]), tuple(base.hi[len(base.lo) :])
        for k in range(1, EXTRA_DIGITS + 1):
            first, last = number * 10**k, (number + 1) * 10**k - 1
            intervals.append(((*head, first + offset), (*head, last + offset, *tail)))
    return Place(base.found["node_id"], tuple(intervals))


def _decimal(address_type: str, number: int) -> bool:
    """Whether a level writes its numbers in decimal digits (Integer, Perek, Mishnah ...; not a daf)."""
    from sefaria.model.schema import AddressType

    try:
        return all(AddressType.to_str_by_address_type(address_type, "en", n) == str(n) for n in (number, number * 10))
    except Exception:
        return False


# The forms of each spelling (by `form`, or by `consonantal_form`); of them, those attested at the place when any of
# the spelling's forms is, else all of them; the entries their lookups name, each once and primary when a kept form
# marks it so, with the stored fields picked by name and their lexicon; primary first, then by id (the old read's
# `_id` order).
_ENTRIES_SQL = """
WITH spelling AS (
    SELECT * FROM unnest(%(k)s::int[], %(form)s::text[], %(c_form)s::text[]) AS s(k, form, c_form)
), here AS MATERIALIZED (
    SELECT coalesce(array_agg(p.chunk_id), '{}') AS ids
    FROM unnest(%(lo)s::text[], %(hi)s::text[]) AS b(lo, hi)
    JOIN placement p ON p.node_id = %(node)s
         AND p.address_numbers >= string_to_array(b.lo, '/')::int[]
         AND p.address_numbers <= string_to_array(b.hi, '/')::int[]
    WHERE 0 <> ALL(p.address_numbers)
), found AS MATERIALIZED (
    SELECT s.k, f.word_form_id, coalesce(f.attested_chunk_ids && (SELECT ids FROM here), false) AS at_ref
    FROM spelling s JOIN word_form f ON f.form = s.form
  UNION ALL
    SELECT s.k, f.word_form_id, coalesce(f.attested_chunk_ids && (SELECT ids FROM here), false)
    FROM spelling s JOIN word_form f ON f.consonantal_form = s.c_form
), kept AS (
    SELECT DISTINCT f.word_form_id FROM found f
    WHERE f.at_ref OR NOT EXISTS (SELECT 1 FROM found g WHERE g.k = f.k AND g.at_ref)
), named AS (
    SELECT l.lexicon_entry_id, bool_or(l.is_primary) AS is_primary
    FROM kept JOIN word_form_lookup l ON l.word_form_id = kept.word_form_id
    GROUP BY l.lexicon_entry_id
)
SELECT e.lexicon_entry_id, e.headword, x.lexicon_id, x.name, x.metadata,
       (SELECT jsonb_object_agg(f.key, f.value) FROM jsonb_each(e.content) AS f WHERE f.key = ANY(%(fields)s))
FROM named n
JOIN lexicon_entry e ON e.lexicon_entry_id = n.lexicon_entry_id
JOIN lexicon x ON x.lexicon_id = e.lexicon_id
ORDER BY n.is_primary DESC, e.lexicon_entry_id
"""


def _path(address) -> str:
    return "/".join(str(n) for n in address)


def entries(reader, spellings, place: Place | None = None) -> list[tuple]:
    """(entry id, headword, lexicon id, lexicon name, lexicon metadata, {field: value}) of the entries named by the
    forms of `spellings` ((`form` or `c_form`, value) pairs, each tried as the old lookup tried it), in the old order:
    1 statement. With a `place`, of a spelling's forms those attested there are kept when there are any."""
    if not spellings:
        return []
    intervals = place.intervals if place is not None else ()
    return reader.fetch(
        _ENTRIES_SQL,
        {
            "k": list(range(len(spellings))),
            "form": [value if field == "form" else None for field, value in spellings],
            "c_form": [value if field == "c_form" else None for field, value in spellings],
            "lo": [_path(lo) for lo, _ in intervals],
            "hi": [_path(hi) for _, hi in intervals],
            "node": place.node_id if place is not None else None,
            "fields": list(ENTRY_FIELDS),
        },
    )
