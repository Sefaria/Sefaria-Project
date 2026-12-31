"""Versions as the Mongo-shaped documents `Version` loads (domain `version`), and their text on demand (domain `text`).

A version is one EDITION_WORK row with its EDITION (complete-model.md 4.1). The document has today's field names:

* identity: `title` (the work), `versionTitle`, `actualLanguage`, `direction` (EDITION); `language`, the legacy en/he
  bucket, is derived from the direction (it equals it in every version, complete-model.md 4.1); `languageFamilyName`
  is EDITION.language_family_name where stored, else derived from the language as `Version._normalize` does;
* per-work settings (EDITION_WORK): `isPrimary`, `isSource`, `priority`, `status` ("locked"), `method`,
  `hasManuallyWrappedRefs`;
* edition values with per-work overrides (Decided 49): the EDITION_WORK column when set (`''` = this work has no
  value), else the EDITION column; null means the field is absent;
* `_id`: the ObjectId of EDITION_WORK.public_id (the Mongo version id; Decided 22). Nothing orders by it.

Not stored, so never present: `formatAsPoetry`, `versionUrl`, `extendedNotes`, `extendedNotesHebrew` (no data in the
local dump), and a blank value (`""` or null) is absent (the loader stores no blank values, complete-model.md 4.1).

Order (Decided, complete-model.md 4.1 "Version order"): priority (descending, missing last), then the primary edition
first, then the edition title. VersionSet's default sort `(priority desc, _id asc)` is served in that order.

Text. A document carries no `chapter`. `lazy_chapter` on the document (see `PgDoc`) builds it when a caller reads it:

* without a projection: the whole version (every jagged-array node of the canonical structure), read only on access;
* with `Ref.part_projection()`: only the top-level sections the projection names, read from the placements in that
  address range (what Mongo's `$slice` returned), only on access, and for every version of one query at once.
"""

from __future__ import annotations

import contextlib
import contextvars
from collections import defaultdict

from bson import ObjectId

from text_model.repository import text_content, text_plain
from text_model.repository.addresses import shared

# Mongo field -> (EDITION_WORK override column = EDITION column, kind) (text_model.migration.editions.EDITION_FIELDS)
EDITION_FIELDS = {
    "versionTitleInHebrew": "title_he",
    "shortVersionTitle": "short_title",
    "shortVersionTitleInHebrew": "short_title_he",
    "license": "license",
    "versionSource": "origin_url",
    "heversionSource": "origin_url_he",
    "purchaseInformationURL": "purchase_url",
    "purchaseInformationImage": "purchase_image_url",
    "versionNotes": "description",
    "versionNotesInHebrew": "description_he",
    "digitizedBySefaria": "is_digitized_by_sefaria",
}
METADATA_FIELDS = (
    "title",
    "versionTitle",
    "language",
    "actualLanguage",
    "languageFamilyName",
    "direction",
    "isSource",
    "isPrimary",
    "status",
    "priority",
    "method",
    "hasManuallyWrappedRefs",
    *EDITION_FIELDS,
)

_DOCS_SQL = """
SELECT ew.public_id, w.title, w.work_id, e.edition_id, e.title, e.language, e.language_family_name, e.direction,
       ew.is_original_language, ew.is_primary_edition, ew.is_locked, ew.priority, ew.creation_method,
       ew.has_manual_citation_links,
       e.dibbur_hamatchil_close, e.dibbur_hamatchil_separator, ew.dibbur_hamatchil_close,
       ew.dibbur_hamatchil_separator,
       {pairs}
FROM edition_work ew JOIN edition e ON e.edition_id = ew.edition_id JOIN work w ON w.work_id = ew.work_id
{where}
""".format(pairs=", ".join(f"ew.{c}, e.{c}" for c in EDITION_FIELDS.values()), where="{where}")


class PgDoc(dict):
    """A version document rebuilt from Postgres. `lazy_chapter` (a callable) builds `chapter` when it is read, as a
    key (`doc["chapter"]`, `doc.get("chapter")`) or, through `Version`, as an attribute. Other metadata attributes
    are plain keys."""

    lazy_chapter = None
    first_position = None  # callable: (key path, sections) of the first segment with text (FirstPositions)
    edition_id = None
    work_id = None

    def __missing__(self, key):
        if key == "chapter" and self.lazy_chapter is not None:
            value = self.lazy_chapter()
            self["chapter"] = value
            return value
        raise KeyError(key)

    def get(self, key, default=None):
        if key == "chapter" and key not in self and self.lazy_chapter is not None:
            return self[key]
        return super().get(key, default)


def _number(value):
    """NUMERIC as Mongo had it: an integer scale was an int, a fractional one a float."""
    if value is None:
        return None
    return int(value) if value.as_tuple().exponent >= 0 else float(value)


def _language_family(actual, stored, legacy):
    if stored:
        return stored
    from sefaria.constants.model import LANGUAGE_CODES

    return LANGUAGE_CODES.get(actual) or LANGUAGE_CODES.get(legacy)


class VersionRow:
    """One version: its document plus what text reads need (edition, work, dibbur hamatchil rules)."""

    __slots__ = ("doc", "edition_id", "work_id", "rules", "priority", "is_primary", "edition_title")

    def __init__(self, doc, edition_id, work_id, rules, priority, is_primary, edition_title):
        self.doc = doc
        self.edition_id = edition_id
        self.work_id = work_id
        self.rules = rules
        self.priority = priority
        self.is_primary = is_primary
        self.edition_title = edition_title

    def copy(self) -> VersionRow:
        """The row with a document of its own (documents are changed by their readers)."""
        doc = PgDoc(self.doc)
        doc.edition_id, doc.work_id = self.doc.edition_id, self.doc.work_id
        return VersionRow(
            doc, self.edition_id, self.work_id, self.rules, self.priority, self.is_primary, self.edition_title
        )


def version_rows(reader, titles=None, public_ids=None, pinned=None) -> list[VersionRow]:
    """Version rows of the works named `titles`, or of the versions `public_ids`, or of every work: 1 statement.

    `pinned` ({document field: [values]}, from the equality conditions of a query: `versionTitle`, `direction`,
    `language`) narrows the statement to the versions that can match, so a read of one version builds one document
    instead of one per version of the work (56 for Genesis). The caller still applies the whole query.

    Inside `addresses.shared_lookups` the versions of a work are read once: all of them, also for a query pinned to
    one direction (`/api/texts` asks for each language and then for the list), but not for one that names a version."""
    lookups = shared()
    if lookups is None or titles is None:
        return _read_version_rows(reader, titles, public_ids, pinned)
    known, titles = lookups["versions"], list(dict.fromkeys(titles))
    missing = [title for title in titles if title not in known]
    if missing and "versionTitle" in (pinned or {}):
        return _read_version_rows(reader, titles, pinned=pinned)
    if missing:
        read = {title: [] for title in missing}
        for row in _read_version_rows(reader, missing):
            read[row.doc["title"]].append(row)
        known.update(read)
    return [
        row.copy()
        for title in titles
        for row in known[title]
        if all(row.doc.get(field_name) in values for field_name, values in (pinned or {}).items())
    ]


def _read_version_rows(reader, titles=None, public_ids=None, pinned=None) -> list[VersionRow]:
    from text_model.markup.model import EditionRules

    conds, params = [], []
    if titles is not None:
        conds.append("w.title = ANY(%s)")
        params.append(list(titles))
    elif public_ids is not None:
        conds.append("ew.public_id = ANY(%s)")
        params.append(list(public_ids))
    for field_name, values in (pinned or {}).items():
        if field_name == "versionTitle":
            conds.append("e.title = ANY(%s)")
            params.append(list(values))
        elif field_name == "direction":
            conds.append("e.direction = ANY(%s)")
            params.append(list(values))
        elif field_name == "language":  # the legacy bucket: "he" for rtl, "en" for any other direction or none
            langs = set(values)
            if not langs & {"he", "en"}:
                return []
            if langs == {"he"}:
                conds.append("e.direction = 'rtl'")
            elif langs == {"en"}:
                conds.append("e.direction IS DISTINCT FROM 'rtl'")
    where = ("WHERE " + " AND ".join(conds)) if conds else ""
    out = []
    for row in reader.fetch(_DOCS_SQL.format(where=where), tuple(params)):
        (
            public_id,
            title,
            work_id,
            edition_id,
            vtitle,
            language,
            family,
            direction,
            is_original,
            is_primary,
            is_locked,
            priority,
            method,
            manual_links,
            e_close,
            e_sep,
            w_close,
            w_sep,
        ) = row[:18]
        pairs = row[18:]
        legacy = "he" if direction == "rtl" else "en"
        doc = PgDoc(_id=ObjectId(public_id), title=title, versionTitle=vtitle, language=legacy)
        doc["actualLanguage"] = language
        doc["languageFamilyName"] = _language_family(language, family, legacy)
        if direction is not None:
            doc["direction"] = direction
        if is_original is not None:
            doc["isSource"] = is_original
        doc["isPrimary"] = bool(is_primary)
        if is_locked:
            doc["status"] = "locked"
        prio = _number(priority)
        if prio is not None:
            doc["priority"] = prio
        if method is not None:
            doc["method"] = method
        if manual_links is not None:
            doc["hasManuallyWrappedRefs"] = manual_links
        for i, field_name in enumerate(EDITION_FIELDS):
            override, edition_value = pairs[2 * i], pairs[2 * i + 1]
            value = override if override is not None else edition_value
            if value is None or value == "":
                continue
            doc[field_name] = value
        doc.edition_id, doc.work_id = edition_id, work_id
        out.append(
            VersionRow(
                doc,
                edition_id,
                work_id,
                EditionRules.for_work(e_close, e_sep, w_close, w_sep),
                prio,
                bool(is_primary),
                vtitle,
            )
        )
    return out


_tie_order = ["decided"]


@contextlib.contextmanager
def mongo_tie_order():
    """Within this block versions that tie on priority are ordered by their Mongo id (EDITION_WORK.public_id), i.e. as
    MongoDB ordered them, instead of the decided order. For the parity suites only: it shows that a difference is the
    tie-break and nothing else (rule `version_order_tie`). Never used by the application."""
    _tie_order.append("mongo_id")
    try:
        yield
    finally:
        _tie_order.pop()


def order_key(row: VersionRow):
    """The decided version order: priority descending (missing last), the primary edition first, then the title."""
    p = row.priority
    if _tie_order[-1] == "mongo_id":
        return (p is None, -(p or 0), str(row.doc["_id"]))
    return (p is None, -(p or 0), not row.is_primary, row.edition_title)


# ---------------------------------------------------------------------------------------------------------------------
# content conditions of Ref.condition_query (which versions have text at a ref)
# ---------------------------------------------------------------------------------------------------------------------

EMPTY_VALUES = ["", [], 0]


def is_content_condition(key: str) -> bool:
    return key == "chapter" or key.startswith("chapter.")


def _parse_content_key(layout, key: str):
    """(node, raw index prefix) a `chapter.<key>...<index>...` path names, or (None, None) for a schema (dict) node,
    which matches every version that has the key (all of them: versions are created with the full skeleton)."""
    parts = key.split(".")[1:]
    keys, indices = [], []
    for part in parts:
        if part.isdigit() and (
            indices or layout.node_for_path(keys) is not None and layout.node_for_path(keys).kind == "jagged_array"
        ):
            indices.append(int(part))
        else:
            keys.append(part)
    node = layout.node_for_path(keys)
    return node, tuple(indices)


def _address_bounds(node, raw_prefix):
    """(lo, hi) displayed address bounds of everything under the raw position prefix of a node."""
    if not raw_prefix:
        return None, None
    shown = []
    for level, raw in enumerate(raw_prefix):
        shown.append(text_content.displayed_number(raw_prefix[:level], raw, node.offsets))
    depth = node.depth or len(shown)
    return tuple(shown), (*shown, *(text_content.MAX_INT,) * (depth - len(shown)))


_HAS_TEXT_SQL = """
SELECT DISTINCT ce.edition_id
FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE p.node_id = %s AND ce.edition_id = ANY(%s) {range}
"""


def editions_with_text(reader, layout, condition_key, condition, edition_ids) -> set:
    """The editions among `edition_ids` that satisfy one content condition of Ref.condition_query. Supported shapes
    (the only ones the code base sends): `{"$exists": True}` on a schema node, and `{"$exists": True, "$nin": [...]}`
    / `{"$exists": True, "$elemMatch": {"$nin": [...]}}` on a jagged-array node or a position in it. 1 statement;
    inside `addresses.shared_lookups` it asks about every version of the work read so far, and not again."""
    from text_model.repository.mongo_face import UnsupportedQuery

    if not isinstance(condition, dict) or condition.get("$exists") is not True:
        raise UnsupportedQuery(f"content condition {condition_key}: {condition!r} is not supported on Postgres")
    rest = {k: v for k, v in condition.items() if k != "$exists"}
    node, raw_prefix = _parse_content_key(layout, condition_key)
    if not rest:
        if node is not None and node.kind != "jagged_array":
            return set(edition_ids)  # a dict key present in every version (the skeleton)
        if node is None:
            raise UnsupportedQuery(f"content condition {condition_key!r} names no node on Postgres")
    nonempty = rest == {"$nin": EMPTY_VALUES} or rest == {"$elemMatch": {"$nin": EMPTY_VALUES}}
    if not nonempty or node is None or node.kind != "jagged_array":
        raise UnsupportedQuery(f"content condition {condition_key}: {condition!r} is not supported on Postgres")
    lo, hi = _address_bounds(node, raw_prefix)
    # `$elemMatch` matches only an array with a non-empty element: a string placed at the prefix itself (where a
    # section belongs, its address padded with 0 below the prefix, Decided 54) does not match it in MongoDB
    below = "AND p.address_numbers[%s] <> 0" if "$elemMatch" in rest else ""
    lookups = shared()
    asked, found, ask = set(), set(), set(edition_ids)
    if lookups is not None:
        asked, found = lookups["editions"].setdefault((node.node_id, raw_prefix, bool(below)), (asked, found))
        if asked.issuperset(edition_ids):
            return found.intersection(edition_ids)
        for rows in lookups["versions"].values():
            ask.update(r.edition_id for r in rows if r.work_id == layout.work_id)
        ask -= asked
    params = [node.node_id, list(ask)]
    if lo is not None:
        params += [list(lo), list(hi)]
    if below:
        params.append(len(raw_prefix) + 1)
    sql = _HAS_TEXT_SQL.format(range=(text_content._RANGE_SQL if lo is not None else "") + " " + below)
    found.update(e for (e,) in reader.fetch(sql, tuple(params)))
    asked.update(ask)
    return found.intersection(edition_ids)


# ---------------------------------------------------------------------------------------------------------------------
# projections: part_projection slices, and whole versions
# ---------------------------------------------------------------------------------------------------------------------


class SliceLoader:
    """The text a `Ref.part_projection()` names, for every version of one query: the node at `path`, top-level array
    positions `start`..`start + limit - 1` (all of them when `limit` is None). Read on first access, for all the
    versions at once (1 statement: the cells with their stored rendering; without it, the cells, then the strings)."""

    def __init__(self, reader, layout, path, start=0, limit=None):
        self.reader = reader
        self.layout = layout
        self.path = tuple(path)
        self.start = start
        self.limit = limit
        self.rows: dict = {}  # edition_id -> VersionRow
        self._content = None

    def add(self, row: VersionRow):
        self.rows[row.edition_id] = row

    def _load(self):
        node = self.layout.node_for_path(self.path)
        self._content = {}
        if node is None or node.kind != "jagged_array" or not self.rows:
            return
        lo = hi = None
        if self.limit is not None:
            first = text_content.displayed_number((), self.start, node.offsets)
            last = text_content.displayed_number((), self.start + self.limit - 1, node.offsets)
            lo, hi = (first,), (last, *(text_content.MAX_INT,) * (node.depth - 1))
        prefetched = current_prefetch()
        hit = (
            prefetched.slice(self.layout.work_id, self.path, self.start, self.limit, set(self.rows))
            if prefetched
            else None
        )
        if hit is not None:  # read in bulk with other sections (prefetched_sections): every edition of the work
            rendered = hit
        elif text_plain.enabled():  # the stored rendering (Decided 65); a missing row is rendered from its pieces
            rendered = text_plain.node_html(
                self.reader, [node.node_id], list(self.rows), lo, hi, {e: r.rules for e, r in self.rows.items()}
            )
        else:
            rows = text_content.node_cells(self.reader, [node.node_id], list(self.rows), lo, hi)
            rendered = text_content.render_node_rows(self.reader, rows, {e: r.rules for e, r in self.rows.items()})
        # Mongo's `$slice` returns every element of the version's array in the range, empty sections included, and
        # the array reaches the version's last section with text: a version with text after the slice has all
        # `limit` elements. Callers trim the slice by position (TextChunk._trim_text cuts the end of a range in
        # the last element), so the slice must keep that length.
        full = self._continues_after(node, hi) if self.limit is not None and self.limit > 1 else set()
        for edition_id in self.rows:
            items = [
                (text_content.raw_indices(a, node.offsets), html)
                for a, html in rendered.get((node.node_id, edition_id), [])
            ]
            content = text_content.build_jagged(items, node.depth, self.start)
            if edition_id in full:
                content.extend(([] if node.depth > 1 else "") for _ in range(self.limit - len(content)))
            self._content[edition_id] = content

    _CONTINUES_SQL = """
    SELECT e.edition_id FROM unnest(%s::int[]) AS e(edition_id)
    WHERE EXISTS (SELECT 1 FROM placement p JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
                  AND ce.edition_id = e.edition_id
                  WHERE p.node_id = %s AND p.address_numbers > %s)
    """

    def _continues_after(self, node, hi) -> set:
        """The editions with text in the node after the address `hi`: 1 statement."""
        rows = self.reader.fetch(self._CONTINUES_SQL, (list(self.rows), node.node_id, list(hi)))
        return {e for (e,) in rows}

    def chapter(self, edition_id):
        """The projected `chapter`: the dict path down to the node (as Mongo returns a projection) holding the slice."""
        if self._content is None:
            self._load()
        value = self._content.get(edition_id, [])
        for key in reversed(self.path):
            value = {key: value}
        return value


def version_chapter(reader, layout, edition_id, rules):
    """The whole `chapter` of one version: every jagged-array node of the canonical structure, in the Mongo shape (a
    dict of node keys for a complex work, a jagged array for a simple one). 1 statement for the cells, then the
    strings."""
    if text_plain.enabled() and layout.structure_id:  # the stored rendering (Decided 65)
        rendered = text_plain.structure_html(reader, layout.structure_id, [edition_id], {edition_id: rules})
    else:
        rows = text_content.structure_cells(reader, layout.structure_id, [edition_id]) if layout.structure_id else []
        rendered = text_content.render_node_rows(reader, rows, {edition_id: rules})
    by_node = {}
    for node in layout.jagged_nodes():
        items = [
            (text_content.raw_indices(a, node.offsets), html)
            for a, html in rendered.get((node.node_id, edition_id), [])
        ]
        by_node[node.node_id] = text_content.build_jagged(items, node.depth)

    kept = set(layout.by_path.values())

    def build(node_id):
        node = layout.nodes[node_id]
        if node.kind == "jagged_array" and not layout.children.get(node_id):
            return by_node.get(node_id, [])
        if node.kind == "dictionary":
            return None
        concrete = [c for c in layout.children.get(node_id, []) if layout.nodes[c].kind != "dictionary"]
        if not concrete:
            return []  # SchemaNode.create_content: a node without concrete children is a leaf of the skeleton
        out = {}
        for child in concrete:
            if child not in kept:
                continue
            value = build(child)
            if value is not None:
                out[layout.nodes[child].path[-1]] = value
        return out

    if layout.root_id is None:
        return []
    return build(layout.root_id)


def projection_slice(proj: dict):
    """(content path keys, start, limit) of a `Ref.part_projection()`, or None when `proj` is not one. The projection
    includes the metadata fields and `chapter[.keys]`, either `1` (a whole node) or `{"$slice": [start, limit]}`;
    a `...hacky_dummy_key` entry only restricts the dict and is ignored."""
    chapter_keys = [k for k in proj if k == "chapter" or k.startswith("chapter.")]
    real = [k for k in chapter_keys if not k.endswith(".hacky_dummy_key")]
    if len(real) != 1:
        return None
    key = real[0]
    path = tuple(key.split(".")[1:])
    value = proj[key]
    if value in (1, True):
        return path, 0, None
    if isinstance(value, dict) and set(value) == {"$slice"}:
        start, limit = value["$slice"]
        return path, start, limit
    return None


_FIRST_TEXT_SQL = """
SELECT p.node_id, p.address_numbers
FROM edition_work ew JOIN structure s ON s.work_id = ew.work_id AND s.is_canonical
JOIN placement p ON p.structure_id = s.structure_id
JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id AND ce.edition_id = ew.edition_id
WHERE ew.public_id = %s
ORDER BY p.ordinal LIMIT 1
"""


_FIRST_TEXTS_SQL = """
SELECT e.edition_id, f.node_id, f.address_numbers
FROM unnest(%s::int[]) AS e(edition_id)
CROSS JOIN LATERAL (
    SELECT p.node_id, p.address_numbers FROM placement p
    JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id AND ce.edition_id = e.edition_id
    WHERE p.structure_id = %s ORDER BY p.ordinal LIMIT 1
) f
"""


class FirstPositions:
    """`first_text_position` for every version of one query and work, read on first use with 1 statement."""

    def __init__(self, reader, layout):
        self.reader = reader
        self.layout = layout
        self.edition_ids: list = []
        self._found = None

    def get(self, edition_id):
        if any(n.kind == "dictionary" for n in self.layout.nodes.values()):
            return None
        if self._found is None:
            self._found = {}
            if self.layout.structure_id is not None:
                for e, node_id, address in self.reader.fetch(
                    _FIRST_TEXTS_SQL, (self.edition_ids, self.layout.structure_id)
                ):
                    node = self.layout.nodes[node_id]
                    self._found[e] = (node.path, [i + 1 for i in text_content.raw_indices(address, node.offsets)])
        return self._found.get(edition_id, (None, None))


def first_text_position(public_id: str):
    """(schema key path of the leaf, 1-based array sections) of a version's first segment with text, ((None, None)
    when it has none), or None when its work has dictionary (virtual) nodes, whose first entry is not a placement
    question: 2 statements (the work's layout is cached)."""
    from text_model.repository import library_docs

    reader = library_docs.Reader()
    rows = reader.fetch("SELECT work_id FROM edition_work WHERE public_id = %s", (public_id,))
    if not rows:
        return None
    layout = text_content.work_layout(reader, rows[0][0])
    if any(n.kind == "dictionary" for n in layout.nodes.values()):
        return None
    found = reader.fetch(_FIRST_TEXT_SQL, (public_id,))
    if not found:
        return None, None
    node_id, address = found[0]
    node = layout.nodes[node_id]
    return node.path, [i + 1 for i in text_content.raw_indices(address, node.offsets)]


_TRANSLATIONS_SQL = """
SELECT w.work_id, w.title, ew.priority, e.title, e.direction, e.language, e.language_family_name, ew.public_id
FROM edition_work ew JOIN edition e ON e.edition_id = ew.edition_id JOIN work w ON w.work_id = ew.work_id
WHERE e.language = %s {complete}
"""


def translation_documents(lang):
    """What translations_api reads (Mongo: an aggregation of `texts` with `$lookup`s of `index` and `vstate`), from a
    join over EDITION_WORK, EDITION and WORK: the versions in `lang` (only of works flagged complete in English when
    `lang` is "en"), each with its index fields and first section, in the aggregation's order (`order[0]`,
    `order[1]`, priority descending; `order[1]` is not stored, complete-model.md section 2). Without `lang`: the
    distinct languages. 2 statements."""
    from sefaria.model import library
    from text_model.repository import library_docs
    from text_model.repository.availability import first_section_refs

    reader = library_docs.Reader()
    if lang is None:
        return [
            lang
            for (lang,) in reader.fetch(
                "SELECT DISTINCT e.language FROM edition e JOIN edition_work ew "
                "ON ew.edition_id = e.edition_id ORDER BY 1"
            )
        ]
    rows = reader.fetch(_TRANSLATIONS_SQL.format(complete="AND w.is_complete_en" if lang == "en" else ""), (lang,))
    refs = first_section_refs(reader, list({(title, work_id) for work_id, title, *_ in rows}))
    docs = []
    for _work_id, title, priority, vtitle, direction, language, family, public_id in rows:
        legacy = "he" if direction == "rtl" else "en"
        doc = {
            "title": title,
            "versionTitle": vtitle,
            "language": legacy,
            "languageFamilyName": _language_family(language, family, legacy),
            "vstate": [{"first_section_ref": refs.get(title)}],
            "index": [],
            "_tie": public_id if _tie_order[-1] == "mongo_id" else vtitle,
        }
        prio = _number(priority)
        if prio is not None:
            doc["priority"] = prio
        try:
            index = library.get_index(title)
        except Exception:  # noqa: BLE001 -- no index document: the $lookup finds nothing
            index = None
        if index is not None:
            info = {"title": index.title, "categories": index.categories}
            for key in ("dependence", "order", "collective_title"):
                if getattr(index, key, None) is not None:
                    info[key] = getattr(index, key)
            doc["index"] = [info]
        docs.append(doc)

    def key(doc):
        order = (doc["index"][0].get("order") if doc["index"] else None) or []
        first = order[0] if order else None
        second = order[1] if len(order) > 1 else None
        p = doc.get("priority")
        return (first is not None, first or 0, second is not None, second or 0, p is None, -(p or 0))

    # ties: by title, then by version title (Mongo's were its storage order; mongo_tie_order() reproduces that)
    docs.sort(key=lambda d: (d["title"], d.pop("_tie")))
    docs.sort(key=key)
    return docs


def group_by_work(rows):
    out = defaultdict(list)
    for r in rows:
        out[r.work_id].append(r)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# many sections at once (get_links with text)
# ---------------------------------------------------------------------------------------------------------------------

_PREFETCH: contextvars.ContextVar = contextvars.ContextVar("text_model_prefetch", default=None)

# The projected sections of many refs, every chunk-edition of the work in each: a request is (k, node_id, first) for the
# top-level position `first` of a node (what SliceLoader reads for a `$slice` of one position: every address from
# [first] up to, not including, [first + 1]), or (k, node_id, NULL) for a whole node.
_PREFETCH_CELLS_SQL = """
SELECT r.k, p.node_id, p.address_numbers, p.ordinal, ce.edition_id, ce.string_ids, ce.string_separator, ce.chunk_id
FROM unnest(%(k)s::int[], %(node)s::int[], %(first)s::int[]) AS r(k, node_id, first)
JOIN placement p ON p.node_id = r.node_id
     AND p.address_numbers >= ARRAY[r.first] AND p.address_numbers < ARRAY[r.first + 1]
JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE r.first IS NOT NULL
UNION ALL
SELECT r.k, p.node_id, p.address_numbers, p.ordinal, ce.edition_id, ce.string_ids, ce.string_separator, ce.chunk_id
FROM unnest(%(k)s::int[], %(node)s::int[], %(first)s::int[]) AS r(k, node_id, first)
JOIN placement p ON p.node_id = r.node_id
JOIN chunk_edition ce ON ce.chunk_id = p.chunk_id
WHERE r.first IS NULL
"""


class Prefetched:
    """Version rows and projected sections read in bulk (see prefetched_sections)."""

    def __init__(self):
        self.rows_by_title: dict = {}  # work title -> [VersionRow]
        self.slices: dict = {}  # (work_id, path, start, limit) -> {(node_id, edition_id): [(address, html)]}
        self.edition_sets: dict = {}  # work_id -> {frozenset of the editions of one direction}

    def version_rows(self, titles):
        """Copies of the prefetched version rows of `titles` (documents are mutated by their readers), or None when
        one of them was not prefetched."""
        if titles is None or any(t not in self.rows_by_title for t in titles):
            return None
        return [row.copy() for title in titles for row in self.rows_by_title[title]]

    def slice(self, work_id, path, start, limit, edition_ids):
        """The prefetched slice for a loader of exactly the editions of one direction (a merged `TextChunk`), else
        None: only the strings that merge can choose were rendered (see prefetched_sections)."""
        found = self.slices.get((work_id, tuple(path), start, limit))
        if found is None or frozenset(edition_ids) not in self.edition_sets.get(work_id, ()):
            return None
        return found


def current_prefetch() -> Prefetched | None:
    return _PREFETCH.get()


@contextlib.contextmanager
def prefetched_sections(orefs, needed=None):
    """While active, `VersionSet` queries on these refs' works and merged `TextChunk` reads of their sections (all the
    versions of one direction) take the version rows and the text from one bulk read instead of reading per ref: the
    version rows of every work (1 statement), the works' layouts (1 statement per work not read before in the
    process), the cells of every section in every edition of its work (1 statement), and the strings a merge can take
    (`_render_merge_choices`; 4 statements per 1,000 strings). A ref whose projection is not one section (`$slice` of
    one top-level position) or a whole node, and any other read, is read as usual.

    `needed` ({section ref: [(first, last) array positions]}, 0-based, as `JaggedArray.subarray` takes them) limits
    the strings rendered to those positions; the others hold NOT_READ. Only for a caller that reads nothing of a
    section but those positions and the array's shape (get_links: `subarray`, `distance`)."""
    from text_model.repository import library_docs

    if current_prefetch() is not None:  # nested: the outer one stays
        yield current_prefetch()
        return
    pre = Prefetched()
    reader = library_docs.Reader()
    orefs = list(dict.fromkeys(orefs))
    titles = sorted({o.index.title for o in orefs})
    for r in version_rows(reader, titles=titles) if titles else []:
        pre.rows_by_title.setdefault(r.doc["title"], []).append(r)
    work_of = {t: rows[0].work_id for t, rows in pre.rows_by_title.items()}
    requests = {}  # SliceLoader key -> (node_id, displayed number of the top-level position or None)
    wanted = {}  # SliceLoader key -> (node, needed position ranges) when `needed` is given
    for oref in orefs:
        work_id = work_of.get(oref.index.title)
        proj = oref.part_projection() if work_id is not None else None
        spec = projection_slice(proj) if proj else None
        if spec is None or spec[2] not in (None, 1):
            continue
        path, start, limit = spec
        layout = text_content.work_layout(reader, work_id)
        node = layout.node_for_path(path)
        if node is None or node.kind != "jagged_array":
            continue
        first = text_content.displayed_number((), start, node.offsets) if limit is not None else None
        requests[(work_id, tuple(path), start, limit)] = (node.node_id, first)
        if needed is not None:  # as displayed addresses, which placements hold
            wanted[(work_id, tuple(path), start, limit)] = [
                (_displayed(lo, node.offsets), _displayed(hi, node.offsets)) for lo, hi in needed.get(oref, [])
            ]
    if requests:
        keys = list(requests)
        params = {
            "k": list(range(len(keys))),
            "node": [requests[key][0] for key in keys],
            "first": [requests[key][1] for key in keys],
        }
        # in reading order per request, as SliceLoader's statement returns them
        rows = sorted(reader.fetch(_PREFETCH_CELLS_SQL, params), key=lambda r: (r[0], r[3]))
        version = {(r.work_id, r.edition_id): r for rs in pre.rows_by_title.values() for r in rs}
        rank = {}
        for rs in pre.rows_by_title.values():
            for i, r in enumerate(sorted(rs, key=order_key)):
                rank[(r.work_id, r.edition_id)] = i
        for rs in pre.rows_by_title.values():
            by_direction = defaultdict(set)
            for r in rs:
                by_direction[r.doc.get("direction")].add(r.edition_id)
            pre.edition_sets[rs[0].work_id] = {frozenset(e) for d, e in by_direction.items() if d is not None}
        htmls = _render_merge_choices(reader, rows, keys, version, rank, wanted if needed is not None else None)
        for key in keys:
            pre.slices[key] = defaultdict(list)
        for i, (k, node_id, address, _o, edition_id, _s, _sep, _c) in enumerate(rows):
            pre.slices[keys[k]][(node_id, edition_id)].append((tuple(address), htmls.get(i, NOT_READ)))
    token = _PREFETCH.set(pre)
    try:
        yield pre
    finally:
        _PREFETCH.reset(token)


# What a prefetched cell holds when its string was not read: never chosen by a merge (an edition before it in version
# order has a non-empty string at the same address), and never served, because only a merged read of exactly one
# direction's editions takes a prefetched slice (Prefetched.slice).
NOT_READ = "\x00not read\x00"


def _displayed(raw, offsets) -> tuple:
    """The displayed address of array positions `raw` (text_content.raw_indices inverted)."""
    out = []
    for level, position in enumerate(raw):
        out.append(text_content.displayed_number(raw[:level], position, offsets))
    return tuple(out)


def _in_ranges(address, ranges) -> bool:
    """Is the displayed address (a tuple) inside one of the (first, last) address ranges (a shorter bound covers
    every address below it)?"""
    for lo, hi in ranges:
        if lo <= address[: len(lo)] and address[: len(hi)] <= hi:
            return True
    return False


def _render_merge_choices(reader, rows, keys, version, rank, wanted=None) -> dict:
    """{row index: html} for the cells a merge of one direction's versions takes (`merge_texts`: at each address, the
    first version in version order with a non-empty string): per request, address and direction, the cell of the
    first edition in version order is rendered, and the next one only when that renders empty. Rendering every
    edition's string of every linked section (every translation of a Talmud page...) was most of the time of a link
    read with text. With `wanted` ({key: displayed address ranges}), only the addresses in the ranges."""
    candidates = defaultdict(list)  # (k, address, direction) -> [(rank, row index)]
    for i, (k, _n, address, _o, edition_id, _s, _sep, _c) in enumerate(rows):
        row = version.get((keys[k][0], edition_id))
        if row is None:
            continue
        if wanted is not None and not _in_ranges(tuple(address), wanted[keys[k]]):
            continue
        candidates[(k, tuple(address), row.doc.get("direction"))].append((rank[(keys[k][0], edition_id)], i))
    queues = [sorted(c) for c in candidates.values()]
    out = {}
    while queues:
        wanted = [q.pop(0)[1] for q in queues]
        cells = []
        for i in wanted:
            k, _n, _a, _o, edition_id, sids, sep, chunk_id = rows[i]
            cells.append((chunk_id, edition_id, sids, sep, version[(keys[k][0], edition_id)].rules))
        if text_plain.enabled():  # the stored rendering (Decided 65): 1 statement per round
            htmls = text_plain.cells_html(reader, cells)
        else:
            htmls = text_content.render_cells(reader, [c[2:] for c in cells])
        for i, html in zip(wanted, htmls):
            out[i] = html
        queues = [q for q, i in zip(queues, wanted) if not out[i] and q]  # an empty string: the merge looks further
    return out
