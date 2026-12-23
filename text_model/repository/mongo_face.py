"""A read-only stand-in for the MongoDB collections of a text-model domain served by Postgres.

`AbstractMongoRecord` / `AbstractMongoSet` (sefaria/model/abstract.py) call `find_one`, `find` (with `sort`, `skip`,
`limit`, `distinct`) and `count_documents` on `getattr(db, collection)`. When the class's domain is on Postgres they
call the same methods on `collection_for(name)` instead, which evaluates the query on documents rebuilt from Postgres
(`text_model.repository.library_docs`).

Only the query shapes the code base actually sends to these collections are supported (the calls of Index, IndexSet,
Term, TermSet, TermScheme, NonUniqueTerm(Set), Category(Set) in sefaria/, reader/ and api/); any other shape raises
`UnsupportedQuery`, and every
write raises `PostgresWriteNotImplemented`. Nothing here ever reads or writes MongoDB.

Supported, on any document field (dotted paths, numeric path parts index into lists, a list value matches when one
element matches, as in Mongo):
  * equality with a scalar, a list (whole-list equality) or None (missing or null);
  * `{"$in": [...]}` (None in the list also matches a missing field), `{"$exists": bool}`, `{"$all": [...]}`,
    `{"$elemMatch": {field: condition, ...}}` (field conditions as above, no operator at its top), `{"$regex": str, "$options": "i"?}`;
  * a top-level `{"$or": [query, ...]}` or `{"$and": [query, ...]}`;
  * projections: None, or an inclusion projection `{field: 1, ...}` of top-level fields;
  * sort: a field name or a list of (field, 1 | -1); skip; limit. `hint` is refused.

For `index`, a query that pins `title` reads only those works; any other query is first evaluated on the top-level
fields of all works (a handful of statements), and only the matching works' trees (`schema`, `alt_structs`) are then
built, unless the query names a tree field.
"""

from __future__ import annotations

import re

from text_model.repository import library_docs

SUPPORTED_COLLECTIONS = ("index", "term", "term_scheme", "category", "non_unique_terms", "texts", "vstate")
TREE_FIELDS = ("schema", "alt_structs")
# Fields Postgres does not keep (complete-model.md section 2): a query on one would silently match nothing, so it raises.
NOT_STORED_FIELDS = {"term": {"category", "good_to_promote", "order", "description"}}
_MISSING = object()


class UnsupportedQuery(NotImplementedError):
    """A query shape the Postgres face does not implement (it never falls back to MongoDB)."""


class PostgresWriteNotImplemented(NotImplementedError):
    """Writes of the library-metadata domain to Postgres are a later slice."""


# ---------------------------------------------------------------------------------------------------------------------
# matching
# ---------------------------------------------------------------------------------------------------------------------


def _values(doc, path: list[str]):
    """Every value reachable at `path`, expanding lists the way Mongo does (a numeric part indexes a list)."""
    if not path:
        return [doc]
    head, rest = path[0], path[1:]
    if isinstance(doc, dict):
        if head not in doc:
            return [_MISSING]
        return _values(doc[head], rest)
    if isinstance(doc, list):
        if head.isdigit():
            i = int(head)
            return _values(doc[i], rest) if i < len(doc) else [_MISSING]
        out = []
        for item in doc:
            out.extend(v for v in _values(item, path) if v is not _MISSING)
        return out or [_MISSING]
    return [_MISSING]


def _equals(value, expected) -> bool:
    if expected is None:
        return value is _MISSING or value is None
    if value is _MISSING:
        return False
    if isinstance(value, list) and not isinstance(expected, list):
        return any(_equals(v, expected) for v in value)
    return value == expected


# Comparison operators (topics, webpages): MongoDB compares only values of the same type class
_COMPARISONS = {
    "$gt": lambda a, b: a > b,
    "$gte": lambda a, b: a >= b,
    "$lt": lambda a, b: a < b,
    "$lte": lambda a, b: a <= b,
}


def _comparable(a, b) -> bool:
    numbers = (int, float)
    if isinstance(a, bool) or isinstance(b, bool):
        return isinstance(a, bool) and isinstance(b, bool)
    if isinstance(a, numbers) and isinstance(b, numbers):
        return True
    return type(a) is type(b)


def _check_operators(cond: dict, field: str):
    unknown = set(cond) - {"$in", "$exists", "$all", "$elemMatch", "$regex", "$options", *_COMPARISONS, "$ne", "$nin"}
    if unknown:
        raise UnsupportedQuery(f"operators {sorted(unknown)} on {field!r} are not supported on Postgres")


def _matches_condition(values, cond, field) -> bool:
    if isinstance(cond, re.Pattern):
        # a compiled pattern as the value is a regex match, as pymongo sends it (Ref.condition_query's actual_lang)
        flat = [x for v in values if v is not _MISSING for x in (v if isinstance(v, list) else [v])]
        return any(isinstance(x, str) and cond.search(x) for x in flat)
    if isinstance(cond, dict) and any(k.startswith("$") for k in cond):
        _check_operators(cond, field)
        ok = True
        if "$exists" in cond:
            present = any(v is not _MISSING for v in values)
            ok = ok and present == bool(cond["$exists"])
        if "$in" in cond:
            ok = ok and any(_equals(v, e) for v in values for e in cond["$in"])
        if "$all" in cond:
            flat = [x for v in values if v is not _MISSING for x in (v if isinstance(v, list) else [v])]
            ok = ok and all(e in flat for e in cond["$all"])
        if "$elemMatch" in cond:
            sub = cond["$elemMatch"]
            if not isinstance(sub, dict) or any(k.startswith("$") for k in sub):
                raise UnsupportedQuery(f"$elemMatch {sub!r} on {field!r} is not supported on Postgres")
            items = [x for v in values if isinstance(v, list) for x in v]
            ok = ok and any(isinstance(x, dict) and matches(x, sub) for x in items)
        if "$ne" in cond:
            ok = ok and not any(_equals(v, cond["$ne"]) for v in values)
        if "$nin" in cond:
            ok = ok and not any(_equals(v, e) for v in values for e in cond["$nin"])
        for op, compare in _COMPARISONS.items():
            if op in cond:
                flat = [x for v in values if v is not _MISSING for x in (v if isinstance(v, list) else [v])]
                ok = ok and any(_comparable(x, cond[op]) and compare(x, cond[op]) for x in flat)
        if "$regex" in cond:
            options = cond.get("$options", "")
            if set(options) - {"i"}:
                raise UnsupportedQuery(f"$regex options {options!r} are not supported on Postgres")
            rx = re.compile(cond["$regex"], re.IGNORECASE if "i" in options else 0)
            flat = [x for v in values if v is not _MISSING for x in (v if isinstance(v, list) else [v])]
            ok = ok and any(isinstance(x, str) and rx.search(x) for x in flat)
        return ok
    if isinstance(cond, dict):
        raise UnsupportedQuery(f"sub-document equality on {field!r} is not supported on Postgres")
    return any(_equals(v, cond) for v in values)


def matches(doc: dict, query: dict) -> bool:
    for field, cond in query.items():
        if field == "$or":
            if not isinstance(cond, list) or not cond:
                raise UnsupportedQuery(f"$or {cond!r} is not supported on Postgres")
            if not any(matches(doc, q) for q in cond):
                return False
            continue
        if field == "$and":  # the category helpers' path queries (sefaria/helper/category.py)
            if not isinstance(cond, list) or not cond:
                raise UnsupportedQuery(f"$and {cond!r} is not supported on Postgres")
            if not all(matches(doc, q) for q in cond):
                return False
            continue
        if field.startswith("$"):
            raise UnsupportedQuery(f"top-level operator {field!r} is not supported on Postgres")
        if not _matches_condition(_values(doc, field.split(".")), cond, field):
            return False
    return True


def _query_fields(query: dict) -> set[str]:
    out = set()
    for field, cond in query.items():
        if field in ("$or", "$and"):
            for q in cond:
                out |= _query_fields(q)
        else:
            out.add(field.split(".")[0])
    return out


def _project(doc: dict, proj):
    if proj is None:
        return doc
    if not isinstance(proj, dict) or any(v not in (1, True) for v in proj.values()) or any("." in k for k in proj):
        raise UnsupportedQuery(f"projection {proj!r} is not supported on Postgres (inclusion of top-level fields only)")
    keep = set(proj) | {"_id"}
    return {k: v for k, v in doc.items() if k in keep}


def _sort_key(field):
    path = field.split(".")

    def key(doc):
        values = [v for v in _values(doc, path) if v is not _MISSING and v is not None]
        # Mongo puts missing / null first in ascending order
        return (0, 0) if not values else (1, min(values))

    return key


# ---------------------------------------------------------------------------------------------------------------------
# collection and cursor
# ---------------------------------------------------------------------------------------------------------------------


class Cursor:
    def __init__(self, collection: Collection, query, proj):
        self._collection = collection
        self._query = query or {}
        self._proj = proj
        self._sort = []
        self._skip = 0
        self._limit = 0
        self._docs = None
        self._docs_have_trees = False

    def sort(self, key_or_list, direction=1):
        if isinstance(key_or_list, str):
            self._sort = [(key_or_list, direction)]
        else:
            self._sort = [(k, d) for k, d in key_or_list]
        return self

    def skip(self, n):
        self._skip = n or 0
        return self

    def limit(self, n):
        self._limit = n or 0
        return self

    def hint(self, _index):
        raise UnsupportedQuery("index hints are not supported on Postgres")

    def _materialize(self, with_trees=True):
        """The matching documents; `with_trees=False` when the caller reads no `schema` / `alt_structs` (a distinct,
        or a projection without them), so those are not built."""
        if self._proj is not None and not set(self._proj) & set(TREE_FIELDS):
            with_trees = False
        if self._docs is None or (with_trees and not self._docs_have_trees):
            self._docs_have_trees = with_trees
            docs = self._collection.find_documents(self._query, with_trees=with_trees)
            for field, direction in reversed(self._sort):
                if direction not in (1, -1):
                    raise UnsupportedQuery(f"sort direction {direction!r} is not supported on Postgres")
                docs = sorted(docs, key=_sort_key(field), reverse=direction == -1)
            docs = docs[self._skip :]
            if self._limit:
                docs = docs[: self._limit]
            self._docs = [_project(d, self._proj) for d in docs]
        return self._docs

    def __iter__(self):
        return iter(self._materialize())

    def distinct(self, field):
        out = []
        for doc in self._materialize(with_trees=field.split(".")[0] in TREE_FIELDS):
            for v in _values(doc, field.split(".")):
                for x in v if isinstance(v, list) else [v]:
                    if x is not _MISSING and x not in out:
                        out.append(x)
        return out


def _title_work_ids(reader, query):
    """For an index query that pins `title` (a string, or `$in` strings), the ids of those works, so only they are
    built (the matcher still checks the whole query). None: every work."""
    cond = query.get("title")
    if isinstance(cond, str):
        titles = [cond]
    elif isinstance(cond, dict) and set(cond) == {"$in"} and all(isinstance(t, str) for t in cond["$in"]):
        titles = list(cond["$in"])
    else:
        return None
    if library_docs.SHEET_INDEX["title"] in titles:
        return None  # the code-level Sheet document comes with the unfiltered build
    return [wid for (wid,) in reader.fetch("SELECT work_id FROM work WHERE title = ANY(%s)", (titles,))]


def _pinned_names(reader, query):
    """The names of the terms a term query can match, from the name, the scheme or the title it pins (`name`,
    `scheme`, `titles.text` or `titles: {$elemMatch: {text}}` equal to a string, or `$in` strings for the name and the
    titles), or None: every term is built. The matcher still checks the whole query."""
    names = _pinned_strings(query, "name")
    if names is not None:
        return names
    scheme = query.get("scheme") if isinstance(query.get("scheme"), str) else None
    titles = _pinned_strings(query, "titles.text")
    element = query.get("titles")
    if titles is None and isinstance(element, dict) and set(element) == {"$elemMatch"}:
        if isinstance(element["$elemMatch"], dict):
            titles = _pinned_strings(element["$elemMatch"], "text")
    if scheme is None and titles is None:
        return None
    return library_docs.term_names(reader, scheme, titles)


class Collection:
    """Read-only, Mongo-flavoured access to one rebuilt collection."""

    def __init__(self, name: str):
        if name not in SUPPORTED_COLLECTIONS:
            raise UnsupportedQuery(f"collection {name!r} is not served by the Postgres face")
        self.name = name

    def find_documents(self, query: dict, with_trees=True) -> list[dict]:
        query = query or {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"query {query!r} is not supported on Postgres")
        not_stored = _query_fields(query) & NOT_STORED_FIELDS.get(self.name, set())
        if not_stored:
            raise UnsupportedQuery(f"{self.name} fields {sorted(not_stored)} are not stored in Postgres")
        reader = library_docs.Reader()
        if self.name == "index":
            docs = library_docs.index_top_documents(reader, _title_work_ids(reader, query))
            if _query_fields(query) & set(TREE_FIELDS):
                library_docs.add_trees(reader, docs)
                return [d for d in docs if matches(d, query)]
            chosen = [d for d in docs if matches(d, query)]
            if with_trees:
                library_docs.add_trees(reader, chosen)
            else:
                for d in chosen:
                    d.pop("_work_id", None)
            return chosen
        if self.name == "term":
            names = _pinned_names(reader, query)
            if names is not None and not names:
                return []
            return [d for d in library_docs.term_documents(reader, names) if matches(d, query)]
        build = {
            "term": library_docs.term_documents,
            "term_scheme": library_docs.term_scheme_documents,
            "category": library_docs.category_documents,
            "non_unique_terms": library_docs.non_unique_term_documents,
        }[self.name]
        return [d for d in build(reader) if matches(d, query)]

    # reads -----------------------------------------------------------------------------------------------------------
    def find(self, query=None, projection=None):
        return Cursor(self, query, projection)

    def find_one(self, query=None, projection=None):
        for doc in self.find(query, projection).limit(1):
            return doc
        return None

    def count_documents(self, query, skip=0, limit=0, hint=None):
        cursor = self.find(query).skip(skip).limit(limit)
        if hint:
            cursor.hint(hint)
        return len(cursor._materialize())

    # writes ----------------------------------------------------------------------------------------------------------
    def _refuse(self, *_args, **_kwargs):
        raise PostgresWriteNotImplemented(
            f"writing {self.name!r} is not implemented on Postgres yet (TEXT_STORAGE_BACKEND=postgres serves the "
            "index domain read-only)"
        )

    insert_one = insert_many = replace_one = update_one = update_many = delete_one = delete_many = _refuse
    find_one_and_update = find_one_and_replace = find_one_and_delete = bulk_write = _refuse


# ---------------------------------------------------------------------------------------------------------------------
# texts (domains `version` and `text`)
# ---------------------------------------------------------------------------------------------------------------------

DEFAULT_VERSION_SORT = ["priority", "_id"]


def _pinned_strings(query, field="title"):
    """The strings a query pins `field` to (equal to a string, or `$in` strings), or None."""
    cond = query.get(field)
    if isinstance(cond, str):
        return [cond]
    if isinstance(cond, dict) and set(cond) == {"$in"} and all(isinstance(t, str) for t in cond["$in"]):
        return list(cond["$in"])
    return None


def _title_names(query):
    return _pinned_strings(query, "title")


# Version fields whose pinned values narrow the version statement (versions.version_rows).
PINNABLE_VERSION_FIELDS = ("versionTitle", "direction", "language")


class TextsCursor(Cursor):
    """A cursor over version documents (text_model.repository.versions). The default VersionSet sort, `(priority
    desc, _id asc)`, is served in the decided order (priority, primary edition, title; complete-model.md 4.1): the
    `_id` tie-break is not conserved. Any other sort is applied on top of that order (so ties keep it)."""

    def _materialize(self, with_trees=True):
        if self._docs is None:
            docs = self._collection.find_documents(self._query, self._proj)  # in the decided order
            fields = [f for f, _ in self._sort]
            if fields and fields != DEFAULT_VERSION_SORT:
                if "_id" in fields:
                    raise UnsupportedQuery(f"sort {self._sort!r} on _id is not supported on Postgres (no id order)")
                for f, direction in reversed(self._sort):
                    if direction not in (1, -1):
                        raise UnsupportedQuery(f"sort direction {direction!r} is not supported on Postgres")
                    docs = sorted(docs, key=_sort_key(f), reverse=direction == -1)
            docs = docs[self._skip :]
            if self._limit:
                docs = docs[: self._limit]
            self._docs = docs
        return self._docs


class TextsCollection(Collection):
    """Version documents. A query is split into metadata conditions (evaluated by `matches` on the documents) and the
    content conditions of `Ref.condition_query` (`chapter.<path>`, also inside `$or`), evaluated with one statement
    each against placements and chunk-editions. Projections: none (the whole text on access), metadata fields only,
    `{"chapter": 0}`, or `Ref.part_projection()` (the projected sections on access); see versions.py."""

    def __init__(self):
        super().__init__("texts")

    def find(self, query=None, projection=None):
        return TextsCursor(self, query, projection)

    def find_documents(self, query, projection=None, with_trees=True):
        from text_model.repository import library_docs, text_content, versions

        query = query or {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"query {query!r} is not supported on Postgres")
        meta_query, content_and, content_or = {}, {}, None
        for key, cond in query.items():
            if (
                key == "$or"
                and isinstance(cond, list)
                and any(any(versions.is_content_condition(k) for k in q) for q in cond)
            ):
                if not all(all(versions.is_content_condition(k) for k in q) for q in cond):
                    raise UnsupportedQuery("an $or mixing content and metadata conditions is not supported on Postgres")
                content_or = cond
            elif versions.is_content_condition(key):
                content_and[key] = cond
            else:
                meta_query[key] = cond
        unknown = {k.split(".")[0] for k in _query_fields(meta_query)} - {*versions.METADATA_FIELDS, "_id", "$or"}
        if unknown:
            raise UnsupportedQuery(f"version fields {sorted(unknown)} are not stored in Postgres")
        reader = library_docs.Reader()
        prefetched = versions.current_prefetch()  # get_links with text: read in bulk beforehand
        rows = prefetched.version_rows(_title_names(query)) if prefetched is not None else None
        if rows is None:
            pinned = {f: v for f in PINNABLE_VERSION_FIELDS if (v := _pinned_strings(meta_query, f)) is not None}
            rows = versions.version_rows(reader, titles=_title_names(query), pinned=pinned)
        rows = [r for r in rows if matches(r.doc, meta_query)]
        if content_and or content_or:
            kept = []
            for work_id, work_rows in versions.group_by_work(rows).items():
                layout = text_content.work_layout(reader, work_id)
                eds = {r.edition_id for r in work_rows}
                for key, cond in content_and.items():
                    eds &= versions.editions_with_text(reader, layout, key, cond, eds)
                if content_or is not None:
                    hit = set()
                    for q in content_or:
                        part = set(eds)
                        for key, cond in q.items():
                            part &= versions.editions_with_text(reader, layout, key, cond, part)
                        hit |= part
                    eds = hit
                kept.extend(r for r in work_rows if r.edition_id in eds)
            rows = kept
        rows.sort(key=versions.order_key)
        return self._project_rows(reader, rows, projection)

    @staticmethod
    def _project_rows(reader, rows, projection):
        from text_model.repository import text_content, versions

        slice_spec = None
        keep = None
        drop_id = False
        lazy = projection is None
        if projection is not None:
            if not isinstance(projection, dict):
                raise UnsupportedQuery(f"projection {projection!r} is not supported on Postgres")
            drop_id = projection.get("_id") in (0, False)
            rest = {k: v for k, v in projection.items() if k != "_id"}
            if rest and all(v in (0, False) for v in rest.values()):
                if set(rest) - {"chapter"}:
                    raise UnsupportedQuery(f"exclusion projection {projection!r} is not supported on Postgres")
            elif rest:
                slice_spec = versions.projection_slice(rest)
                chapter_keys = [k for k in rest if k == "chapter" or k.startswith("chapter.")]
                if chapter_keys and slice_spec is None:
                    raise UnsupportedQuery(f"projection {projection!r} is not supported on Postgres")
                if any("." in k for k in rest if k not in chapter_keys):
                    raise UnsupportedQuery(f"projection {projection!r} is not supported on Postgres")
                keep = {k for k in rest if k not in chapter_keys}
        loaders = {}
        firsts = {}
        out = []
        for r in rows:
            doc = r.doc
            if keep is not None or drop_id:
                projected = versions.PgDoc(
                    (k, v)
                    for k, v in doc.items()
                    if (keep is None or k in keep or k == "_id") and not (drop_id and k == "_id")
                )
                projected.edition_id, projected.work_id = doc.edition_id, doc.work_id
                doc = projected
            if slice_spec is not None:
                path, start, limit = slice_spec
                key = (r.work_id, path, start, limit)
                if key not in loaders:
                    loaders[key] = versions.SliceLoader(
                        reader, text_content.work_layout(reader, r.work_id), path, start, limit
                    )
                loaders[key].add(r)
                doc.lazy_chapter = lambda loader=loaders[key], e=r.edition_id: loader.chapter(e)
            elif lazy:
                doc.lazy_chapter = lambda r=r: versions.version_chapter(
                    reader, text_content.work_layout(reader, r.work_id), r.edition_id, r.rules
                )
            if r.work_id not in firsts:
                firsts[r.work_id] = versions.FirstPositions(reader, text_content.work_layout(reader, r.work_id))
            firsts[r.work_id].edition_ids.append(r.edition_id)
            doc.first_position = lambda f=firsts[r.work_id], e=r.edition_id: f.get(e)
            out.append(doc)
        return out


RESOURCE_COLLECTIONS = ("webpages", "websites", "manuscripts", "manuscript_pages", "media", "guide", "passage")
LEXICON_COLLECTIONS = ("lexicon", "lexicon_entry")


def collection_for(name: str) -> Collection:
    if name == "texts":
        return TextsCollection()
    if name == "vstate":
        from text_model.repository.availability import VstateCollection

        return VstateCollection()
    if name in ("topics", "topic_links", "topic_link_types", "topic_data_sources"):
        from text_model.repository import topics

        return topics.collection_for(name)
    if name in RESOURCE_COLLECTIONS:
        from text_model.repository import resources

        return resources.collection_for(name)
    if name in LEXICON_COLLECTIONS:
        from text_model.repository import lexicon

        return lexicon.collection_for(name)
    if name == "links":
        from text_model.repository.links import LinksCollection

        return LinksCollection()
    if name == "history":
        from text_model.repository.write_history import HistoryCollection

        return HistoryCollection()
    return Collection(name)
