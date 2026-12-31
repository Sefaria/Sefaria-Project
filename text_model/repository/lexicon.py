"""Lexicons (domain `lexicon`, slice 7): MongoDB's `lexicon` and `lexicon_entry` documents rebuilt from LEXICON and
LEXICON_ENTRY (complete-model.md section 3, "Dictionaries"), for `Lexicon`, `LexiconEntry` (and its per-lexicon
subclasses, chosen by `parent_lexicon` as today) and their sets.

* lexicon: `name` plus `LEXICON.metadata` (every other field as MongoDB had it). `_id` is the integer `lexicon_id`.
* entry: `headword`, `parent_lexicon` (the lexicon's name) and `LEXICON_ENTRY.content` (every other stored field).
  `prev_hw` / `next_hw` are not stored (complete-model.md section 3, "Not migrated"): the headwords of the entries at
  the previous and next position of the dictionary node (position = `rid` order at load), served for entries that
  have a position. `rid` is not stored and not served. `_id` is the integer `lexicon_entry_id`, which the loader
  assigned per lexicon in `rid` order.

`word_form` is not served from Postgres through the old classes: `WordForm` keeps `storage_domain = None` and reads
MongoDB under every backend (an explicit choice recorded here and in sefaria/model/lexicon.py, not a fallback); the
entries its lookups name come from here. WORD_FORM / WORD_FORM_LOOKUP (later-phase tables, complete-model.md 6.3) are
loaded from MongoDB (text_model/migration/word_forms.py) and read only by `/api/tm/words` (api_lexicon.py).

Query shapes served: `{headword, parent_lexicon}` (also as an `$or` of such pairs: the word lookup), `{parent_lexicon}`
(a whole lexicon), `_id`, and any query on the 11 lexicons. Anything else raises `UnsupportedQuery`, every write
`PostgresWriteNotImplemented`. Nothing here reads MongoDB.
"""

from __future__ import annotations

from text_model.repository import library_docs
from text_model.repository.mongo_face import UnsupportedQuery, matches
from text_model.repository.topics import _ReadOnly

# A test-only hook (sefaria/tests/parity/lexicon_oracle.py). Empty in the application.
MONGO_FORMS: list = []


def lexicon_documents(reader) -> list[dict]:
    return [
        {"_id": lid, "name": name, **(meta or {})}
        for lid, name, meta in reader.fetch("SELECT lexicon_id, name, metadata FROM lexicon ORDER BY lexicon_id")
    ]


_ENTRY_SQL = """
SELECT e.lexicon_entry_id, e.headword, x.name, e.content, p.node_id, p.address_numbers[1]
FROM lexicon_entry e JOIN lexicon x ON x.lexicon_id = e.lexicon_id
LEFT JOIN placement p ON p.chunk_id = e.first_chunk_id
WHERE {where}
ORDER BY e.lexicon_entry_id
"""

# The headwords at the neighbouring positions of entries: (node, position) -> headword.
_NEIGHBOURS_SQL = """
SELECT t.node_id, t.pos, e.headword
FROM unnest(%s::int[], %s::int[]) AS t(node_id, pos)
JOIN placement p ON p.node_id = t.node_id AND p.address_numbers = ARRAY[t.pos, 1]
JOIN lexicon_entry e ON e.first_chunk_id = p.chunk_id
"""


def entry_documents(reader, where: str, params) -> list[dict]:
    rows = reader.fetch(_ENTRY_SQL.format(where=where), params)
    wanted = {(node, pos + d) for _, _, _, _, node, pos in rows if node is not None for d in (-1, 1) if pos + d >= 1}
    neighbours = {}
    if wanted:
        keys = sorted(wanted)
        neighbours = {
            (n, p): hw for n, p, hw in reader.fetch(_NEIGHBOURS_SQL, ([k[0] for k in keys], [k[1] for k in keys]))
        }
    out = []
    for eid, headword, lexicon, content, node, pos in rows:
        doc = {"_id": eid, "headword": headword, "parent_lexicon": lexicon, **(content or {})}
        if node is not None:
            prev_hw, next_hw = neighbours.get((node, pos - 1)), neighbours.get((node, pos + 1))
            if prev_hw is not None:
                doc["prev_hw"] = prev_hw
            if next_hw is not None:
                doc["next_hw"] = next_hw
        out.append(doc)
    return out


def _pairs(query):
    """(headword, lexicon) pairs a query pins: `{headword, parent_lexicon}` or an `$or` of such; None otherwise."""
    clauses = query["$or"] if set(query) == {"$or"} and isinstance(query["$or"], list) else [query]
    pairs = []
    for q in clauses:
        if not isinstance(q, dict) or set(q) != {"headword", "parent_lexicon"}:
            return None
        if not all(isinstance(q[k], str) for k in q):
            return None
        pairs.append((q["headword"], q["parent_lexicon"]))
    return pairs


class LexiconCollection(_ReadOnly):
    name = "lexicon"

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"lexicon query {query!r} is not supported on Postgres")
        docs = [d for d in lexicon_documents(library_docs.Reader()) if matches(d, query)]
        for hook in MONGO_FORMS:
            docs = hook.documents(self.name, query, docs)
        return docs


class LexiconEntryCollection(_ReadOnly):
    name = "lexicon_entry"

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"lexicon_entry query {query!r} is not supported on Postgres")
        reader = library_docs.Reader()
        pairs = _pairs(query) if query else None
        if pairs is not None:
            docs = entry_documents(
                reader,
                "(e.headword, x.name) IN (SELECT * FROM unnest(%s::text[], %s::text[]))",
                ([h for h, _ in pairs], [n for _, n in pairs]),
            )
        elif "_id" in query:
            cond = query["_id"]
            ids = cond["$in"] if isinstance(cond, dict) and set(cond) == {"$in"} else [cond]
            docs = entry_documents(reader, "e.lexicon_entry_id = ANY(%s)", ([i for i in ids if isinstance(i, int)],))
        elif isinstance(query.get("parent_lexicon"), str):
            where, params = "x.name = %s", [query["parent_lexicon"]]
            if isinstance(query.get("headword"), str):
                where, params = where + " AND e.headword = %s", [*params, query["headword"]]
            docs = entry_documents(reader, where, tuple(params))
        else:
            raise UnsupportedQuery(f"lexicon_entry query {query!r} is not supported on Postgres")
        docs = [d for d in docs if matches(d, query)]
        for hook in MONGO_FORMS:
            docs = hook.documents(self.name, query, docs)
        return docs


def collection_for(name: str):
    return {"lexicon": LexiconCollection, "lexicon_entry": LexiconEntryCollection}[name]()
