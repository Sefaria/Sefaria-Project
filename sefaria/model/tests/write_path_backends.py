"""
Backend-aware fixture support for the write-path tests (``wp_*_test.py``): how fixture records are counted and
cleaned up on each text-storage backend.

* **mongo** (the default): records live in MongoDB and are removed with indexed prefix queries (the original
  ``write_path_support`` cleanup, unchanged).
* **postgres** (``SEFARIA_TEXT_BACKEND=postgres``): the text-model records live in the loaded Postgres library and are
  removed by key, in one transaction per title (``purge_work_rows``): never by reloading, never by a broad DELETE.
  MongoDB stays read-only for the whole run: ``MongoGuard`` (active from a ``TitleRegistry``'s creation to its purge)
  wraps the Sefaria Mongo database so that

  - a write to a collection the text model owns (``index``, ``texts``, ``vstate``, ``links``, ``history``, ...)
    raises ``MongoWriteBlocked``: on Postgres nothing may write them (that would be a dual write);
  - a write to a collection that legitimately stays in MongoDB (``notes``, ``profiles``, ``index_queue``,
    ``user_history``, ``sheets``, ``marked_up_text_chunks``, ...) goes to an in-memory overlay for the test, and reads
    of those collections return MongoDB's documents plus the overlay's, so the tests observe the cascades into them
    (a note following an index rename) exactly as on MongoDB, while MongoDB itself is never written. A write that
    would change a real MongoDB document raises ``MongoWriteBlocked`` instead of touching it.

This module is not collected by pytest.
"""

from __future__ import annotations

import copy
import os

import pymongo.database
import regex
from bson import ObjectId

PREFIX = "WPChar"

# Collections whose data the text model owns: on Postgres they must never be written.
TEXT_MODEL_COLLECTIONS = {
    "index",
    "texts",
    "vstate",
    "links",
    "history",
    "term",
    "term_scheme",
    "category",
    "non_unique_terms",
    "topics",
    "topic_links",
    "topic_link_types",
    "topic_data_sources",
    "lexicon",
    "lexicon_entry",
    "webpages",
    "websites",
    "manuscripts",
    "manuscript_pages",
    "media",
    "guide",
    "passage",
}
MAIN_TABLES = (
    "work",
    "node",
    "placement",
    "chunk",
    "chunk_edition",
    "string",
    "edition",
    "edition_work",
    "link",
    "link_end",
    "ref_topic_link",
    "django_topics_topic",
)


def backend_name() -> str:
    from text_model.backend import uses_postgres

    return "postgres" if uses_postgres("text") else "mongo"


# ---------------------------------------------------------------------------------------------------------------------
# MongoDB guard (Postgres runs)
# ---------------------------------------------------------------------------------------------------------------------


class MongoWriteBlocked(RuntimeError):
    """A Postgres run tried to write MongoDB (a text-model collection, or a real document of another collection)."""


def _values(doc, path):
    from text_model.repository.mongo_face import _values as face_values

    return face_values(doc, path)


def _matches(doc, query):
    """The face's matcher, plus top-level $and / $nor and Mongo-flavoured regexes (the `regex` module, as Ref.regex)."""
    from text_model.repository import mongo_face

    rest = {}
    for k, v in (query or {}).items():
        if k == "$and":
            if not all(_matches(doc, q) for q in v):
                return False
        elif k == "$nor":
            if any(_matches(doc, q) for q in v):
                return False
        elif k == "$or":
            if not any(_matches(doc, q) for q in v):
                return False
        elif isinstance(v, dict) and "$regex" in v:
            flags = regex.I if "i" in v.get("$options", "") else 0
            rx = regex.compile(v["$regex"], flags)
            vals = [x for y in _values(doc, k.split(".")) for x in (y if isinstance(y, list) else [y])]
            if not any(isinstance(x, str) and rx.search(x) for x in vals):
                return False
        else:
            rest[k] = v
    return mongo_face.matches(doc, rest) if rest else True


def _project(doc, proj):
    if not proj:
        return copy.deepcopy(doc)
    if isinstance(proj, (list, tuple)):
        proj = dict.fromkeys(proj, 1)
    inc = {k for k, v in proj.items() if v}
    if inc:
        return {k: copy.deepcopy(v) for k, v in doc.items() if k in inc or (k == "_id" and proj.get("_id", 1))}
    return {k: copy.deepcopy(v) for k, v in doc.items() if k not in proj}


class _Result:
    def __init__(self, **kw):
        self.__dict__.update(kw)
        self.acknowledged = True


class _Cursor:
    def __init__(self, docs):
        self._docs = docs
        self._sort = []
        self._skip = 0
        self._limit = 0

    def sort(self, key_or_list, direction=1):
        self._sort = [(key_or_list, direction)] if isinstance(key_or_list, str) else list(key_or_list)
        return self

    def skip(self, n):
        self._skip = n or 0
        return self

    def limit(self, n):
        self._limit = n or 0
        return self

    def hint(self, *_a):
        return self

    def batch_size(self, *_a):
        return self

    def _final(self):
        from text_model.repository.mongo_face import _sort_key

        docs = list(self._docs)
        for field, direction in reversed(self._sort):
            docs = sorted(docs, key=_sort_key(field), reverse=direction == -1)
        docs = docs[self._skip :]
        return docs[: self._limit] if self._limit else docs

    def __iter__(self):
        return iter(self._final())

    def __next__(self):
        docs = self._final()
        if not docs:
            raise StopIteration
        self._docs = docs[1:]
        return docs[0]

    next = __next__

    def count(self, *_a, **_k):
        return len(self._final())

    def distinct(self, field):
        out = []
        for d in self._final():
            for v in _values(d, field.split(".")):
                for x in v if isinstance(v, list) else [v]:
                    if x not in out and not (hasattr(x, "__class__") and x.__class__.__name__ == "object"):
                        out.append(x)
        return out

    def close(self):
        pass


class OverlayCollection:
    """A MongoDB collection seen through the guard: real documents read, writes kept in memory (see the module)."""

    def __init__(self, real, store, writable):
        self._real = real
        self._store = store
        self._writable = writable
        self.name = real.name

    def _blocked(self, what):
        raise MongoWriteBlocked(f"{what} on MongoDB collection {self.name!r} during a Postgres write-path test")

    # ---- reads ----------------------------------------------------------------------------------------------------
    def _overlay_docs(self, query):
        return [d for d in self._store if _matches(d, query or {})]

    def find(self, query=None, projection=None, *args, **kwargs):
        real = list(self._real.find(query or {}, projection))
        mine = [_project(d, projection) for d in self._overlay_docs(query)]
        return _Cursor(real + mine)

    def find_one(self, query=None, projection=None, *args, **kwargs):
        if isinstance(query, ObjectId):
            query = {"_id": query}
        for d in self.find(query, projection).limit(1):
            return d
        return None

    def count_documents(self, query, **kwargs):
        return self._real.count_documents(query or {}) + len(self._overlay_docs(query))

    def estimated_document_count(self, **kwargs):
        return self._real.estimated_document_count() + len(self._store)

    def distinct(self, field, query=None, **kwargs):
        return self.find(query).distinct(field)

    def aggregate(self, pipeline, *args, **kwargs):
        if any("$out" in st or "$merge" in st for st in pipeline):
            self._blocked("aggregate with $out/$merge")
        return self._real.aggregate(pipeline, *args, **kwargs)

    # ---- writes ---------------------------------------------------------------------------------------------------
    def _check_writable(self, what):
        if not self._writable:
            self._blocked(what)

    def _real_hit(self, query):
        return self._real.count_documents(query or {}, limit=1) > 0

    def insert_one(self, doc, *args, **kwargs):
        self._check_writable("insert_one")
        doc.setdefault("_id", ObjectId())
        self._store.append(copy.deepcopy(doc))
        return _Result(inserted_id=doc["_id"])

    def insert_many(self, docs, *args, **kwargs):
        ids = [self.insert_one(d).inserted_id for d in docs]
        return _Result(inserted_ids=ids)

    def replace_one(self, query, doc, upsert=False, *args, **kwargs):
        self._check_writable("replace_one")
        for i, d in enumerate(self._store):
            if _matches(d, query):
                new = copy.deepcopy(doc)
                new.setdefault("_id", d["_id"])
                self._store[i] = new
                return _Result(matched_count=1, modified_count=1, upserted_id=None)
        if self._real_hit(query):
            self._blocked("replace_one of a real document")
        if upsert:
            new = copy.deepcopy(doc)
            new.setdefault("_id", query.get("_id") if isinstance(query.get("_id"), ObjectId) else ObjectId())
            self._store.append(new)
            return _Result(matched_count=0, modified_count=0, upserted_id=new["_id"])
        return _Result(matched_count=0, modified_count=0, upserted_id=None)

    def _apply(self, d, update):
        for op, fields in update.items():
            for k, v in fields.items():
                parts = k.split(".")
                cur = d
                for p in parts[:-1]:
                    cur = cur.setdefault(p, {})
                last = parts[-1]
                if op == "$set":
                    cur[last] = copy.deepcopy(v)
                elif op == "$unset":
                    cur.pop(last, None)
                elif op == "$inc":
                    cur[last] = cur.get(last, 0) + v
                elif op == "$push":
                    cur.setdefault(last, []).append(copy.deepcopy(v))
                elif op == "$addToSet":
                    if v not in cur.setdefault(last, []):
                        cur[last].append(copy.deepcopy(v))
                elif op == "$pull":
                    cur[last] = [x for x in cur.get(last, []) if x != v]
                else:
                    self._blocked(f"update operator {op}")

    def _update(self, query, update, many, upsert, what):
        self._check_writable(what)
        hits = [d for d in self._store if _matches(d, query)]
        if not many:
            hits = hits[:1]
        for d in hits:
            self._apply(d, update)
        if not hits and self._real_hit(query):
            self._blocked(f"{what} of a real document")
        if not hits and upsert:
            new = {k: v for k, v in query.items() if not k.startswith("$") and not isinstance(v, dict)}
            new.setdefault("_id", ObjectId())
            self._apply(new, update)
            self._store.append(new)
            return _Result(matched_count=0, modified_count=0, upserted_id=new["_id"])
        return _Result(matched_count=len(hits), modified_count=len(hits), upserted_id=None)

    def update_one(self, query, update, upsert=False, *args, **kwargs):
        return self._update(query, update, False, upsert, "update_one")

    def update_many(self, query, update, upsert=False, *args, **kwargs):
        return self._update(query, update, True, upsert, "update_many")

    def find_one_and_update(self, query, update, *args, upsert=False, **kwargs):
        before = self.find_one(query)
        self._update(query, update, False, upsert, "find_one_and_update")
        return before

    def _delete(self, query, many, what):
        self._check_writable(what)
        hits = [d for d in self._store if _matches(d, query)]
        if not many:
            hits = hits[:1]
        for d in hits:
            self._store.remove(d)
        if not hits and self._real_hit(query):
            self._blocked(f"{what} of a real document")
        return _Result(deleted_count=len(hits))

    def delete_one(self, query, *args, **kwargs):
        return self._delete(query, False, "delete_one")

    def delete_many(self, query, *args, **kwargs):
        return self._delete(query, True, "delete_many")

    def bulk_write(self, *args, **kwargs):
        self._blocked("bulk_write")

    def create_index(self, *args, **kwargs):
        return None

    def __getattr__(self, name):
        attr = getattr(self._real, name)
        if callable(attr) and name not in ("with_options", "full_name", "database"):
            self._blocked(f"{name}()")
        return attr


class MongoGuard:
    """While active, the Sefaria MongoDB database (by name) is read through OverlayCollection (see the module)."""

    def __init__(self, db_name):
        self.db_name = db_name
        self.stores: dict[str, list] = {}
        self._saved = None

    def _wrap(self, database, name):
        real = self._saved[1](database, name)
        if database.name != self.db_name:
            return real
        store = self.stores.setdefault(name, [])
        return OverlayCollection(real, store, writable=name not in TEXT_MODEL_COLLECTIONS)

    def start(self):
        if self._saved is not None:
            return
        self._saved = (pymongo.database.Database.__getattr__, pymongo.database.Database.__getitem__)
        guard = self
        orig_getattr = self._saved[0]

        def getattr_(database, name):
            if name.startswith("_"):
                return orig_getattr(database, name)
            return guard._wrap(database, name)

        pymongo.database.Database.__getattr__ = getattr_
        pymongo.database.Database.__getitem__ = lambda database, name: guard._wrap(database, name)

    def stop(self):
        if self._saved is None:
            return
        pymongo.database.Database.__getattr__, pymongo.database.Database.__getitem__ = self._saved
        self._saved = None

    def overlay_counts(self):
        return {name: len(docs) for name, docs in self.stores.items() if docs}


# ---------------------------------------------------------------------------------------------------------------------
# Postgres fixture cleanup, by key
# ---------------------------------------------------------------------------------------------------------------------


def _conn():
    from text_model.repository.write_unit import connect as connect_text_model

    return connect_text_model()


def purge_work_rows(title):
    """Remove every Postgres row the write-path tests can create for the work `title`, by key, in one transaction:
    the work and all it owns (write_library.delete_work without keeping the history), its text history and change-log
    rows, and the editions only it used. Refuses a title outside the fixture prefix."""
    if not title.startswith(PREFIX):
        msg = f"purge_work_rows refuses {title!r}: only {PREFIX} fixture works are purged"
        raise ValueError(msg)
    from text_model.repository.write_library import work_id_for
    from text_model.repository.write_unit import write_unit

    with write_unit(f"test-purge:{title}") as unit:
        work_id = work_id_for(unit, title)
        if work_id is not None:
            chunks = [r[0] for r in unit.execute("SELECT chunk_id FROM chunk WHERE work_id = %s", (work_id,))]
            editions = [
                r[0] for r in unit.execute("SELECT edition_id FROM edition_work WHERE work_id = %s", (work_id,))
            ]
            editions += [
                r[0]
                for r in unit.execute(
                    "SELECT DISTINCT edition_id FROM chunk_edition_history WHERE chunk_id = ANY(%s)", (chunks,)
                )
            ]
            hist_strings = [
                s
                for (ids,) in unit.execute(
                    "SELECT string_ids FROM chunk_edition_history WHERE chunk_id = ANY(%s) AND string_ids IS NOT NULL",
                    (chunks,),
                )
                for s in ids
            ]
            unit.execute("DELETE FROM chunk_edition_history WHERE chunk_id = ANY(%s)", (chunks,))
            # test-made link details / topic-link targets on fixture chunks (the stale-position tests)
            ends = [r[0] for r in unit.execute("SELECT link_end_id FROM link_end WHERE chunk_id = ANY(%s)", (chunks,))]
            links = [r[0] for r in unit.execute("SELECT link_id FROM link_end WHERE link_end_id = ANY(%s)", (ends,))]
            unit.execute("DELETE FROM link_end_detail WHERE link_end_id IN (SELECT link_end_id FROM link_end "
                         "WHERE link_id = ANY(%s))", (links,))  # fmt: skip
            unit.execute("DELETE FROM link_end WHERE link_id = ANY(%s)", (links,))
            unit.execute("DELETE FROM link WHERE link_id = ANY(%s)", (links,))
            # ref-topic links into the fixture work (their subtype and description rows first)
            from text_model.repository.write_topics import delete_ref_links_into

            anchors = [r[0] for r in unit.execute(
                "SELECT a.anchor_id FROM anchor a JOIN structure s USING (structure_id) WHERE s.work_id = %s",
                (work_id,))]  # fmt: skip
            delete_ref_links_into(unit, chunks, anchors, title)
            # resources pointing into the fixture work (webpages, manuscript pages, media, guides of the resource
            # tests, with their subtype rows; bare test-made resources of the stale-position tests), and the lexicon
            # entries whose segments are chunks of the work (a fixture dictionary)
            res = unit.execute(
                "SELECT DISTINCT r.external_resource_id, r.kind FROM resource_target rt JOIN external_resource r "
                "USING (external_resource_id) WHERE rt.chunk_id = ANY(%s) OR rt.anchor_id = ANY(%s)",
                (chunks, anchors),
            )
            from text_model.migration.resources import SUBTYPE_TABLE

            unit.execute("DELETE FROM resource_target WHERE external_resource_id = ANY(%s)", ([r[0] for r in res],))
            for kind in sorted({k for _i, k in res}):
                unit.execute(f"DELETE FROM {SUBTYPE_TABLE[kind]} WHERE external_resource_id = ANY(%s)",
                             ([i for i, k in res if k == kind],))  # fmt: skip
            unit.execute("DELETE FROM external_resource WHERE external_resource_id = ANY(%s)", ([r[0] for r in res],))
            unit.execute("DELETE FROM lexicon_entry WHERE first_chunk_id = ANY(%s)", (chunks,))
            from text_model.repository import write_history

            write_history.delete_unreferenced_strings(unit, hist_strings)
            from text_model.repository.write_library import delete_work

            delete_work(title, archive_history=False)
            from text_model.repository.write_versions import delete_orphan_editions

            delete_orphan_editions(unit, editions)
        unit.execute(
            "DELETE FROM change_log WHERE entity_key = %s OR left(entity_key, %s) IN (%s, %s)",
            (title, len(title) + 1, title + " ", title + ","),
        )
        # link and note records of the fixture (their refs are kept as text in the logged values)
        unit.execute(
            "DELETE FROM change_log WHERE entity_type IN ('link', 'note') "
            "AND (strpos(old_values::text, %s) > 0 OR strpos(new_values::text, %s) > 0)",
            (title, title),
        )
        # the id-map keys of the fixture (work, structures, nodes) and its problem records
        unit.execute(
            "DELETE FROM text_model_migration.id_map WHERE (entity = 'work' AND key = %s) "
            "OR (entity IN ('structure', 'node') AND left(key, %s) = %s)",
            (title, len(title) + 1, title + "|"),
        )
        unit.execute(
            "DELETE FROM text_model_migration.problem WHERE domain = 'write' AND (left(key, %s) = %s "
            "OR strpos(unit, %s) > 0)",
            (len(title), title, title),
        )
        unit.execute(
            "DELETE FROM change_log WHERE new_values->'_legacy'->>'title' = %s OR old_values->>'title' = %s "
            "OR new_values->>'title' = %s",
            (title, title, title),
        )


TOPIC_PREFIX = PREFIX.lower() + "-"  # fixture topics, topic link types and data sources: slug `wpchar-...`


def purge_topic_rows(prefix=TOPIC_PREFIX):
    """Remove the fixture topics, topic link types and topic data sources whose slug starts with `prefix` (default:
    every fixture slug, `wpchar-`; a run passes its own `wpchar-<tag>-`) from Postgres, by key, in one transaction,
    with every row that names them: their ref-topic links (target, descriptions), intra-topic links, titles,
    alternative ids, person rows, stats, pool memberships, work authors. Refuses a prefix outside the fixture prefix.
    Anchors the links created stay (shared rows, as after a link delete); those in a fixture work go with the work."""
    from text_model.migration.ref_topic_links import delete_links
    from text_model.repository.write_topics import delete_topic
    from text_model.repository.write_unit import write_unit

    if not prefix.startswith(TOPIC_PREFIX):
        msg = f"purge_topic_rows refuses {prefix!r}: only {TOPIC_PREFIX} fixture topics are purged"
        raise ValueError(msg)
    n = len(prefix)
    with write_unit("test-purge:topics") as unit:

        def ids_of(table, column):
            return [r[0] for r in unit.execute(
                f"SELECT {column} FROM {table} WHERE left(slug, %s) = %s", (n, prefix))]  # fmt: skip

        ids = ids_of("django_topics_topic", "topic_id")
        types = ids_of("topic_link_type", "topic_link_type_id")
        sources = ids_of("topic_data_source", "topic_data_source_id")
        rids = [r[0] for r in unit.execute(
            "SELECT external_resource_id FROM ref_topic_link WHERE topic_id = ANY(%s) OR topic_link_type_id = ANY(%s)",
            (ids, types))]  # fmt: skip
        with unit.conn.cursor() as cur:
            delete_links(cur, rids)
        unit.execute(
            "DELETE FROM topic_link WHERE from_topic_id = ANY(%s) OR to_topic_id = ANY(%s) "
            "OR topic_link_type_id = ANY(%s)",
            (ids, ids, types),
        )
        unit.execute("UPDATE topic_link SET topic_data_source_id = NULL WHERE topic_data_source_id = ANY(%s)",
                     (sources,))  # fmt: skip
        unit.execute("UPDATE ref_topic_link SET topic_data_source_id = NULL WHERE topic_data_source_id = ANY(%s)",
                     (sources,))  # fmt: skip
        for tid in ids:
            delete_topic(tid)
        unit.execute("DELETE FROM topic_link_type WHERE topic_link_type_id = ANY(%s)", (types,))
        unit.execute("DELETE FROM topic_data_source WHERE topic_data_source_id = ANY(%s)", (sources,))
        unit.execute(
            "DELETE FROM text_model_migration.problem WHERE domain = 'write' "
            "AND (left(coalesce(key, ''), %s) = %s OR strpos(unit, %s) > 0)",
            (n, prefix, prefix),
        )


def purge_postgres_prefix():
    """Every fixture work (title prefix), and fixture editions and change-log rows left without a work; every
    fixture topic, link type and data source (slug prefix `wpchar-`); every fixture resource, lexicon, category,
    term, scheme and linker term (write_path_vocab_backends)."""
    from sefaria.model.tests.write_path_vocab_backends import (
        purge_lexicon_rows,
        purge_resource_rows,
        purge_vocabulary_rows,
    )

    purge_topic_rows()
    purge_resource_rows()
    purge_lexicon_rows(entries_only=True)
    conn = _conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT title FROM work WHERE left(title, %s) = %s", (len(PREFIX) + 1, PREFIX + " "))
            titles = [r[0] for r in cur.fetchall()]
    finally:
        conn.close()
    for t in titles:
        purge_work_rows(t)
    from text_model.repository.write_unit import write_unit
    from text_model.repository.write_versions import delete_orphan_editions

    with write_unit("test-purge:editions") as unit:
        eds = [r[0] for r in unit.execute(
            "SELECT edition_id FROM edition WHERE left(title, %s) = %s", (len(PREFIX) + 1, PREFIX + " "))]  # fmt: skip
        unit.execute("DELETE FROM chunk_edition_history WHERE edition_id = ANY(%s)", (eds,))
        delete_orphan_editions(unit, eds)
        unit.execute("DELETE FROM change_log WHERE left(entity_key, %s) = %s", (len(PREFIX) + 1, PREFIX + " "))
    purge_resource_rows()  # (resources left with a ref as written after their fixture work went)
    purge_lexicon_rows()
    purge_vocabulary_rows()


def postgres_leftover_counts():
    conn = _conn()
    p = PREFIX + " "
    try:
        with conn.cursor() as cur:
            out = {}
            for name, sql in {
                "work": "SELECT count(*) FROM work WHERE left(title, %s) = %s",
                "edition": "SELECT count(*) FROM edition WHERE left(title, %s) = %s",
                "change_log": "SELECT count(*) FROM change_log WHERE left(entity_key, %s) = %s",
                "chunk_edition_history": "SELECT count(*) FROM chunk_edition_history h JOIN edition e USING "
                "(edition_id) WHERE left(e.title, %s) = %s",
            }.items():
                cur.execute(sql, (len(p), p))
                out[name] = cur.fetchone()[0]
            for name, table in (("topic", "django_topics_topic"), ("topic_link_type", "topic_link_type"),
                                ("topic_data_source", "topic_data_source")):  # fmt: skip
                cur.execute(
                    f"SELECT count(*) FROM {table} WHERE left(slug, %s) = %s", (len(TOPIC_PREFIX), TOPIC_PREFIX)
                )
                out[name] = cur.fetchone()[0]
            from sefaria.model.tests.write_path_vocab_backends import leftover_counts

            out.update(leftover_counts(cur))  # resources, lexicons, terms, categories
            return out
    finally:
        conn.close()


def main_table_counts() -> dict:
    """Exact row counts of the main tables (the drift check before and after a write-path run)."""
    conn = _conn()
    try:
        with conn.cursor() as cur:
            out = {}
            for t in MAIN_TABLES:
                cur.execute(f"SELECT count(*) FROM {t}")
                out[t] = cur.fetchone()[0]
            return out
    finally:
        conn.close()


if os.environ.get("WP_PRINT_COUNTS"):  # pragma: no cover -- a manual check: python -m ...write_path_backends
    print(main_table_counts())
