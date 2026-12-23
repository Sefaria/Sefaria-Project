"""The loader's units, run by the write path on one work inside a write unit (complete-model.md Decided 58).

The write path must produce exactly the rows the loader produces for the same content, so it does not re-derive the
loader's rules: it runs the loader's own per-work functions (`works.load_works`, `works.load_base_texts`,
`structures.load_work`, `refnodes.load_work`, `strings.StringBatch`, ...) with

* `DocMongo`: a stand-in for the read-only Mongo database that serves the documents the write is about (the index
  document being saved, the version documents being written) instead of MongoDB, which the write path never reads
  or writes;
* `WriteContext`: the loader's `Context` on the write unit's connection and transaction: `ctx.ids` (the id map, in the
  same transaction), `ctx.copy`, `ctx.execute`; `ctx.problem` goes to the unit's problem list (domain `write`,
  recorded after the commit).
"""

from __future__ import annotations

from text_model.migration.base import Context, Options
from text_model.repository.mongo_face import UnsupportedQuery, matches


class _DocCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, *_args, **_kwargs):
        return self  # the documents come in the order they were given (one work's documents)

    def limit(self, n):
        if n:
            self._docs = self._docs[:n]
        return self

    def __iter__(self):
        return iter(self._docs)


def _project(doc, proj):
    if not proj:
        return dict(doc)
    if all(v in (0, False) for v in proj.values()):
        return {k: v for k, v in doc.items() if k not in proj}
    keep = {k.split(".")[0] for k, v in proj.items() if v}
    return {k: v for k, v in doc.items() if k in keep or k == "_id"}


class _DocCollection:
    def __init__(self, name, docs, fallback=None):
        self.name = name
        self._docs = docs
        self._fallback = fallback

    def find(self, query=None, projection=None):
        if self._fallback is not None:
            return _DocCursor(self._fallback(query or {}, projection))
        return _DocCursor(_project(d, projection) for d in self._docs if matches(d, query or {}))

    def find_one(self, query=None, projection=None):
        for d in self.find(query, projection):
            return d
        return None

    def count_documents(self, query, **_kwargs):
        return sum(1 for _ in self.find(query))

    def __getattr__(self, name):
        raise UnsupportedQuery(f"DocMongo.{self.name}.{name} is not available to the write path")


def _term_documents(query, projection):
    from text_model.repository import library_docs

    names = None
    cond = query.get("name")
    if isinstance(cond, str):
        names = [cond]
    docs = library_docs.term_documents(library_docs.Reader(), names)
    return [_project(d, projection) for d in docs if matches(d, query)]


class DocMongo:
    """The documents of one write, served the way the loaders read Mongo. Collections not given are empty, except
    `term`, read from Postgres (the structures unit checks node titles against shared terms)."""

    def __init__(self, **collections):
        self._collections = collections

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        if name == "term" and "term" not in self._collections:
            return _DocCollection(name, [], fallback=_term_documents)
        return _DocCollection(name, self._collections.get(name, []))

    __getitem__ = __getattr__


class WriteContext(Context):
    """The loader's Context bound to a write unit (no connections of its own, no run bookkeeping)."""

    def __init__(self, unit, mongo: DocMongo, titles, domain="write"):  # noqa: D107 -- no Context.__init__
        self.unit = unit
        self.mongo = mongo
        self.options = Options(titles=list(titles), domains=[domain])
        self.options.extra["scope_titles"] = list(titles)
        self.conn = unit.conn
        self.problem_conn = None
        from text_model.migration.base import ID_COLUMNS, BatchSampler, IdMap

        self.ids = IdMap(self.conn, ID_COLUMNS)
        self.domain = domain
        self.unit_name = unit.label
        self.unit = unit
        self.run_id = None
        self.sampler = BatchSampler(self, None, False)
        self.stats = {}
        self.timings = {}
        self._problem_buffer = []
        self.unit_counts = {}
        self.framework_errors = []
        self.failed_units = []
        self.out = None

    def log(self, msg: str):
        pass

    # loader codes that describe the MongoDB source, not the written content: never recorded by the write path
    SILENT_CODES = frozenset({"vstate_missing"})

    def problem(self, code, key=None, detail=None, entity=None, severity="error"):
        if code in self.SILENT_CODES:
            return
        self.unit.problem(code, key, detail, entity=entity, severity=severity, unit=f"{self.domain}:{self.unit.label}")

    def flush_problems(self):
        pass

    def note_failure(self, unit, error, entity=None):
        raise RuntimeError(f"{unit}: {error}")

    def clear_problems(self, unit):
        pass

    def finish(self):
        """Persist the id-map keys created by the loader's functions (in the unit's transaction)."""
        self.ids.flush()
