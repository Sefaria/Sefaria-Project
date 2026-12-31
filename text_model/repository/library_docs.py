"""Library metadata as the Mongo-shaped documents the model classes load (slice 1, domain `index`).

`Index`, `Term`, `TermScheme`, `NonUniqueTerm` and `Category` stay as they are; when the `index` domain is served by
Postgres (`text_model.backend.uses_postgres("index")`) their records are built from these documents instead of being
read from MongoDB. This is the temporary face of the migration: it rebuilds what the loaders stored, in the shape the
classes read, and nothing more. What the loaders did not keep cannot be rebuilt; such fields are simply absent (the
"Not migrated" notes of docs/text-data-model/complete-model.md sections 2 and 3, and the loaders' problem reports).

Documents are rebuilt on every call (no cache): `index_documents()` reads every work in a fixed number of bulk
statements (about 15, whatever the number of works); `index_documents(work_ids)` does the same for some works only.
`statements` counts the SQL statements a builder ran, for measuring.

`_id` values are synthetic and stable: an ObjectId made of a collection code and the row's key (`synthetic_id`), so
records are not "new" and code that only passes `_id` around keeps working. Nothing may look a document up by it.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from collections import defaultdict

from bson import ObjectId

COLLECTION_CODES = {"index": 1, "term": 2, "term_scheme": 3, "category": 4, "non_unique_terms": 5, "vstate": 6}


def synthetic_id(collection: str, key) -> ObjectId:
    """A stable ObjectId for a rebuilt document: collection code + an integer key, or a hash of a text key."""
    if not isinstance(key, int):
        key = int.from_bytes(hashlib.sha1(str(key).encode("utf-8")).digest()[:10], "big")
    return ObjectId(f"{COLLECTION_CODES[collection]:02x}{key:022x}"[-24:])


# One connection per thread: a psycopg2 connection may be shared between threads, but its statements are then
# serialised and one thread's error or cursor state leaks into the other's (a threaded server, the parity harness's
# pools); per-thread connections keep each thread's reads independent.
_local = threading.local()

# Session settings of the face's connection. `max_parallel_workers_per_gather = 0`: the face's statements are short
# reads of a few hundred rows, and on a large node the planner misestimates an address range (Mishnah Berurah 1:
# about 1,200 placements expected of 17,000) and starts a parallel worker, which costs about 2 ms to launch on a read of
# 0.2 ms (reports/plain_string_read_experiment.md; measured again in reports/read_performance_round1.md).
# `work_mem = 64MB`: the link reads of a chapter or a book sort and hash tens of thousands to a million rows, which the
# server default (4 MB) spills to disk (`LinkSet(Genesis 1)` 2.1-3.7 s -> 1.1-1.4 s, `LinkSet(Genesis)` 22 -> 16 s,
# round 1). A session setting of the face only; the server's own setting is the owner's (see the report).
# `jit = off`: the planner overestimates the statements that walk an anchor's or a node's placements (561,586 rows
# expected of 373), so PostgreSQL compiled them on every run: 10 ms of compilation for 0.4 ms of reading
# (`links.ANCHOR_CHUNKS_SQL` for the links of Isaiah 2:4), once or more per links, topics or manuscripts read.
FACE_SESSION_OPTIONS = "-c max_parallel_workers_per_gather=0 -c work_mem=64MB -c jit=off"


def _connection():
    """One autocommit, read-only psycopg2 connection per thread to the `text_model` database of DATABASES, with
    FACE_SESSION_OPTIONS.

    Not Django's connection for the alias: the library is built while modules are imported (before pytest-django lets
    tests touch Django databases), and a test run must read the real text model the way it reads the real MongoDB,
    never a test copy. Autocommit, so the statements leave no transaction open.

    While a write unit is open on this thread (text_model.repository.write_unit), the unit's connection: what the
    write path reads back sees the rows it has written and not yet committed."""
    from text_model.repository.write_unit import _database_settings, face_connection_override

    _database_settings()  # the writer's database is the one the face reads (before any test renames it)
    override = face_connection_override()
    if override is not None:
        return override
    conn = getattr(_local, "connection", None)
    if conn is None or conn.closed:
        import psycopg2
        from django.conf import settings

        from text_model.db_settings import TEXT_MODEL_DB_ALIAS

        db = settings.DATABASES[TEXT_MODEL_DB_ALIAS]
        params = {
            "dbname": db["NAME"],
            "user": db.get("USER") or None,
            "password": db.get("PASSWORD") or None,
            "host": db.get("HOST") or None,
            "port": db.get("PORT") or None,
            "application_name": "sefaria-text-model-face",
            "options": FACE_SESSION_OPTIONS,
        }
        conn = psycopg2.connect(**{k: v for k, v in params.items() if v is not None})
        conn.set_session(readonly=True, autocommit=True)
        _local.connection = conn
    return conn


class Reader:
    """Runs the builders' SQL on one connection and counts the statements."""

    def __init__(self, connection=None):
        self.connection = connection if connection is not None else _connection()
        self.statements = 0

    def fetch(self, sql, params=()):
        self.statements += 1
        with self.connection.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def _titles(rows) -> list[dict]:
    """Mongo `titles` from (language, title_text, is_primary, display_mode) rows in stored order."""
    out = []
    for language, text, is_primary, display_mode in rows:
        t = {"text": text, "lang": language}
        if is_primary:
            t["primary"] = True
        if display_mode is not None:
            t["presentation"] = display_mode
        out.append(t)
    return out


def _year_list(start, end):
    if start is None:
        return None
    return [start] if start == end else [start, end]


def _number(value):
    """NUMERIC comes back as Decimal with the scale it was written with: `1` was a Mongo int, `1.0` a float."""
    if value is None:
        return None
    return int(value) if value.as_tuple().exponent >= 0 else float(value)


def _json(value):
    """jsonb through Django's connection arrives undecoded (Django leaves decoding to JSONField)."""
    return json.loads(value) if isinstance(value, str) else value


_DUPLICATE_KEY_SUFFIX = re.compile(r"#\d+$")


# ---------------------------------------------------------------------------------------------------------------------
# categories
# ---------------------------------------------------------------------------------------------------------------------


def _category_rows(reader: Reader):
    """category_id -> (parent_id, name, row) and the titled categories' titles."""
    rows = reader.fetch(
        """SELECT c.category_id, c.parent_id, t.name, c.position, c.is_primary, c.search_root, c.description_en,
                  c.description_he, c.short_description_en, c.short_description_he
           FROM category c LEFT JOIN term t ON t.term_id = c.term_id ORDER BY c.category_id"""
    )
    titles = defaultdict(list)
    for cid, language, text, is_primary, display_mode in reader.fetch(
        "SELECT category_id, language, title_text, is_primary, display_mode FROM title WHERE category_id IS NOT NULL "
        "ORDER BY title_id"
    ):
        titles[cid].append((language, text, is_primary, display_mode))
    return rows, titles


def _category_paths(rows, titles) -> dict[int, list[str]]:
    names = {}
    parents = {}
    for cid, parent_id, term_name, *_ in rows:
        parents[cid] = parent_id
        if term_name is not None:
            names[cid] = term_name
        else:
            names[cid] = next((t for lang, t, prim, _ in titles.get(cid, []) if lang == "en" and prim), None)
    paths = {}

    def path(cid):
        if cid not in paths:
            parent = parents[cid]
            paths[cid] = ([*path(parent)] if parent is not None else []) + [names[cid]]
        return paths[cid]

    for cid in parents:
        path(cid)
    return paths


def _toc_sort_key(position, title):
    """TocTree._sort's key for one node: an explicit order first (negative orders last), else the title."""
    return (position < 0, 0, position, "") if position is not None else (False, 0.5, 0, title or "")


def _document_order_key(cat_rows, paths):
    """Sort key of index documents in table-of-contents order: the categories' own TOC keys along the path, then the
    work's `order[0]`, then its title."""
    by_path = {}
    for cid, _parent, _term, position, *_rest in cat_rows:
        by_path[tuple(paths[cid])] = position

    def key(doc):
        cats = doc.get("categories") or []
        cat_key = tuple(_toc_sort_key(by_path.get(tuple(cats[: i + 1])), cats[i]) for i in range(len(cats)))
        order = doc.get("order")
        return (cat_key, _toc_sort_key(order[0] if order else None, doc["title"]), doc["title"])

    return key


def category_documents(reader: Reader | None = None) -> list[dict]:
    reader = reader or Reader()
    rows, titles = _category_rows(reader)
    paths = _category_paths(rows, titles)
    templates = defaultdict(list)
    for cid, scope, slugs in reader.fetch(
        "SELECT category_id, match_scope, term_slugs FROM match_template WHERE category_id IS NOT NULL "
        "ORDER BY category_id, position"
    ):
        templates[cid].append(_match_template(scope, slugs))
    docs = []
    for cid, _parent, term_name, position, is_primary, search_root, en, he, en_short, he_short in rows:
        path = paths[cid]
        doc = {"_id": synthetic_id("category", cid), "lastPath": path[-1], "path": path, "depth": len(path)}
        doc["sharedTitle"] = term_name
        if cid in titles:
            doc["titles"] = _titles(titles[cid])
        for key, value in (
            ("order", position),
            ("isPrimary", is_primary),
            ("searchRoot", search_root),
            ("enDesc", en),
            ("heDesc", he),
            ("enShortDesc", en_short),
            ("heShortDesc", he_short),
        ):
            if value is not None:
                doc[key] = value
        if cid in templates:
            doc["match_templates"] = templates[cid]
        docs.append(doc)
    return docs


# ---------------------------------------------------------------------------------------------------------------------
# terms, term schemes, linker (non-unique) terms
# ---------------------------------------------------------------------------------------------------------------------


def term_names(reader: Reader, scheme: str | None = None, titles=None) -> list[str]:
    """The names of the terms of a scheme, of the terms with one of `titles`, or of those with both: what
    `term_documents` needs to build only them. 1 statement, 2 for titles alone."""
    if scheme is not None:  # only TERM rows have a scheme
        sql = "SELECT t.name FROM term t JOIN term_scheme s ON s.term_scheme_id = t.term_scheme_id WHERE s.name = %s"
        params = (scheme,)
        if titles is not None:
            sql += " AND EXISTS (SELECT 1 FROM title ti WHERE ti.term_id = t.term_id AND ti.title_text = ANY(%s))"
            params = (scheme, list(titles))
        return [name for (name,) in reader.fetch(sql, params)]
    titles = list(titles)
    found = reader.fetch(
        "SELECT coalesce(t.name, ti.term_translation_name) FROM title ti LEFT JOIN term t ON t.term_id = ti.term_id "
        "WHERE ti.title_text = ANY(%s) AND (ti.term_id IS NOT NULL OR ti.term_translation_name IS NOT NULL)",
        (titles,),
    )
    found += reader.fetch(
        "SELECT name FROM section_name WHERE is_in_client_terms AND (name = ANY(%s) OR name_he = ANY(%s))",
        (titles, titles),
    )
    return list(dict.fromkeys(name for (name,) in found))


def term_documents(reader: Reader | None = None, only_names=None) -> list[dict]:
    """The three tables that hold today's terms (complete-model.md section 2): TERM (with titles, scheme and the parasha
    anchor as `ref`), then SECTION_NAME rows that were client terms and are no TERM, then TERM_TRANSLATION. `only_names`:
    only the terms of those names (a query that pins `name`), in the same order."""
    from text_model.repository.addresses import AddressResolver

    reader = reader or Reader()
    pinned = only_names is not None
    name_filter = " WHERE t.name = ANY(%s)" if pinned else ""
    name_params = (list(only_names),) if pinned else ()
    terms = reader.fetch(
        f"""SELECT t.term_id, t.name, s.name, t.anchor_id FROM term t
           LEFT JOIN term_scheme s ON s.term_scheme_id = t.term_scheme_id{name_filter} ORDER BY t.term_id""",
        name_params,
    )
    titles = defaultdict(list)
    for tid, language, text, is_primary, display_mode in reader.fetch(
        "SELECT term_id, language, title_text, is_primary, display_mode FROM title WHERE term_id = ANY(%s) "
        "ORDER BY title_id",
        ([t[0] for t in terms],),
    ):
        titles[tid].append((language, text, is_primary, display_mode))
    anchors = [a for *_, a in terms if a is not None]
    refs = {}
    if anchors:
        resolver = AddressResolver(reader.connection)
        refs = resolver.anchor_refs(anchors)
        reader.statements += resolver.queries
    docs = []
    names = set()
    for tid, name, scheme, anchor_id in terms:
        doc = {"_id": synthetic_id("term", tid), "name": name, "titles": _titles(titles.get(tid, []))}
        if scheme is not None:
            doc["scheme"] = scheme
        if anchor_id is not None:
            doc["ref"] = refs.get(anchor_id)
        docs.append(doc)
        names.add(name)
    for sid, name, name_he in reader.fetch(
        "SELECT section_name_id, name, name_he FROM section_name WHERE is_in_client_terms"
        + (" AND name = ANY(%s)" if pinned else "")
        + " ORDER BY section_name_id",
        name_params,
    ):
        if name in names:
            continue
        docs.append(
            {
                "_id": synthetic_id("term", f"section_name:{sid}"),
                "name": name,
                "titles": _titles([("en", name, True, None), ("he", name_he, True, None)]),
            }
        )
    translations = reader.fetch(
        "SELECT name FROM term_translation" + (" WHERE name = ANY(%s)" if pinned else "") + " ORDER BY name",
        name_params,
    )
    translation_titles = defaultdict(list)
    # `title` has no index on `term_translation_name` (a scan of 135,000 rows): not asked when no name is a translation
    for name, language, text, is_primary, display_mode in (
        reader.fetch(
            "SELECT term_translation_name, language, title_text, is_primary, display_mode FROM title "
            + ("WHERE term_translation_name = ANY(%s)" if pinned else "WHERE term_translation_name IS NOT NULL")
            + " ORDER BY title_id",
            name_params,
        )
        if translations
        else ()
    ):
        translation_titles[name].append((language, text, is_primary, display_mode))
    for (name,) in translations:
        docs.append(
            {
                "_id": synthetic_id("term", f"translation:{name}"),
                "name": name,
                "titles": _titles(translation_titles.get(name, [])),
            }
        )
    return docs


def term_scheme_documents(reader: Reader | None = None) -> list[dict]:
    reader = reader or Reader()
    return [
        {"_id": synthetic_id("term_scheme", sid), "name": name}
        for sid, name in reader.fetch("SELECT term_scheme_id, name FROM term_scheme ORDER BY term_scheme_id")
    ]


def non_unique_term_documents(reader: Reader | None = None) -> list[dict]:
    reader = reader or Reader()
    titles = defaultdict(list)
    for slug, language, text, is_primary, display_mode in reader.fetch(
        "SELECT linker_term_slug, language, title_text, is_primary, display_mode FROM title "
        "WHERE linker_term_slug IS NOT NULL ORDER BY title_id"
    ):
        titles[slug].append((language, text, is_primary, display_mode))
    return [
        {"_id": synthetic_id("non_unique_terms", slug), "slug": slug, "titles": _titles(titles.get(slug, []))}
        for (slug,) in reader.fetch("SELECT slug FROM linker_term ORDER BY slug")
    ]


# ---------------------------------------------------------------------------------------------------------------------
# indexes
# ---------------------------------------------------------------------------------------------------------------------

_WORK_FILTER = " WHERE {col} = ANY(%s)"

# The `Sheet` index (a SheetLibraryNode; sheets stay in Mongo) is not migrated: it stays a code-level special case
# (complete-model.md section 3, "Not migrated"). This is today's document.
SHEET_INDEX = {
    "title": "Sheet",
    "schema": {
        "titles": [{"text": "דף", "primary": True, "lang": "he"}, {"text": "Sheet", "primary": True, "lang": "en"}],
        "nodeType": "SheetLibraryNode",
        "depth": 2,
        "key": "Sheet",
    },
    "categories": ["_unlisted"],
}


def _where(col, work_ids):
    return (_WORK_FILTER.format(col=col), (list(work_ids),)) if work_ids is not None else ("", ())


def _match_template(scope, slugs) -> dict:
    mt = {"term_slugs": list(slugs)}
    if scope is not None:
        mt["scope"] = scope
    return mt


def index_top_documents(reader: Reader | None = None, work_ids=None) -> list[dict]:
    """The top-level fields of index documents (everything but `schema` and `alt_structs`), in title order (see the
    end of the function). Enough to evaluate every supported query."""
    reader = reader or Reader()
    where, params = _where("w.work_id", work_ids)
    works = reader.fetch(
        f"""SELECT w.work_id, w.title, w.category_id, ct.name, w.dependence, w.base_text_mapping,
                   w.composition_year_start, w.composition_year_end, w.publication_year_start,
                   w.publication_year_end, w.era, w.composition_place_key, w.publication_place_key, w.description_en,
                   w.description_he, w.short_description_en, w.short_description_he, w.dedication_en, w.dedication_he,
                   w.is_cited, w.is_hidden, w.category_position, w.corpus, ds.name, w.empty_date_fields,
                   w.has_error_margin
            FROM work w
            LEFT JOIN term ct ON ct.term_id = w.collective_term_id
            LEFT JOIN structure ds ON ds.structure_id = w.default_structure_id
            {where} ORDER BY w.work_id""",
        params,
    )
    cat_rows, cat_titles = _category_rows(reader)
    paths = _category_paths(cat_rows, cat_titles)
    authors = defaultdict(list)
    where, params = _where("wa.work_id", work_ids)
    for wid, slug in reader.fetch(
        f"""SELECT wa.work_id, t.slug FROM work_author wa JOIN django_topics_topic t ON t.topic_id = wa.topic_id
            {where} ORDER BY wa.work_id, wa.position""",
        params,
    ):
        authors[wid].append(slug)
    bases = defaultdict(list)
    where, params = _where("b.work_id", work_ids)
    for wid, title in reader.fetch(
        f"""SELECT b.work_id, coalesce(b.written_title, w.title) FROM work_base_text b
            JOIN work w ON w.work_id = b.base_work_id
            {where} ORDER BY b.work_id, b.position""",
        params,
    ):
        bases[wid].append(title)
    excluded = defaultdict(list)
    where, params = _where("s.work_id", work_ids)
    for wid, name, hidden in reader.fetch(
        f"SELECT s.work_id, s.name, s.is_hidden_in_nav FROM structure s {where} ORDER BY s.work_id, s.position",
        params,
    ):
        if hidden:
            excluded[wid].append("schema" if name is None else name)
    lexicons = {}
    where, params = _where("s.work_id", work_ids)
    for wid, name in reader.fetch(
        f"""SELECT s.work_id, l.name FROM dictionary_node d JOIN node n ON n.node_id = d.node_id
            JOIN structure s ON s.structure_id = n.structure_id AND s.is_canonical
            JOIN lexicon l ON l.lexicon_id = d.lexicon_id {where}""",
        params,
    ):
        lexicons[wid] = name

    docs = []
    for (
        wid,
        title,
        category_id,
        collective,
        dependence,
        btm,
        cy0,
        cy1,
        py0,
        py1,
        era,
        comp_place,
        pub_place,
        en,
        he,
        en_short,
        he_short,
        ded_en,
        ded_he,
        is_cited,
        hidden,
        cat_pos,
        corpus,
        default_struct,
        empty_dates,
        has_error_margin,
    ) in works:
        doc = {
            "_id": synthetic_id("index", wid),
            "title": title,
            "categories": list(paths[category_id]) if category_id is not None else [],
        }
        optional = (
            # an empty author list and a missing one are both "no rows"; Mongo mostly has the empty list
            ("authors", authors.get(wid, [])),
            ("dependence", dependence),
            ("collective_title", collective),
            ("base_text_titles", bases.get(wid)),
            ("base_text_mapping", btm),
            ("compDate", _year_list(cy0, cy1)),
            ("hasErrorMargin", has_error_margin),
            ("pubDate", _year_list(py0, py1)),
            ("era", era),
            ("compPlace", comp_place),
            ("pubPlace", pub_place),
            ("enDesc", en),
            ("heDesc", he),
            ("enShortDesc", en_short),
            ("heShortDesc", he_short),
            ("is_cited", is_cited),
            ("hidden", hidden),
            ("order", [_number(cat_pos)] if cat_pos is not None else None),
            ("corpora", [corpus] if corpus is not None else None),
            ("default_struct", default_struct),
            ("exclude_structs", excluded.get(wid)),
            ("lexiconName", lexicons.get(wid)),
        )
        for key, value in optional:
            if value is not None:
                doc[key] = value
        for key in empty_dates or ():
            doc[key] = []  # Mongo stores an empty list here (WORK.empty_date_fields)
        if ded_en is not None or ded_he is not None:
            doc["dedication"] = {k: v for k, v in (("en", ded_en), ("he", ded_he)) if v is not None}
        doc["_work_id"] = wid
        docs.append(doc)
    # Document order (what an unsorted query returns, and so the order the library meets the works in: it breaks
    # ties among TOC siblings and orders the title list, category shapes and equal-score completions). Mongo's
    # storage order is not stored (owner ruling 2026-11-27); a derived order is used: table-of-contents order, ties
    # by title. Among TOC siblings it equals title order, the best derived tie-break measured (1,238 of 1,269 sibling
    # lists as today; composition date, base-text position and combinations 1,235 to 1,237); outside the TOC it
    # reproduces more of today's output than plain title order (in the HTTP suite 5 failing cases against 7).
    docs.sort(key=_document_order_key(cat_rows, paths))
    if work_ids is None:
        docs.append({"_id": synthetic_id("index", "Sheet"), **copy.deepcopy(SHEET_INDEX), "_work_id": None})
    return docs


class _Tree:
    """The node rows of some works, and everything hanging on them, read in bulk."""

    def __init__(self, reader: Reader, work_ids):
        where, params = _where("s.work_id", work_ids)
        self.structures = defaultdict(list)  # work_id -> [(structure_id, name, is_canonical)]
        for sid, wid, name, is_canonical in reader.fetch(
            f"SELECT s.structure_id, s.work_id, s.name, s.is_canonical FROM structure s {where} "
            "ORDER BY s.work_id, s.position",
            params,
        ):
            self.structures[wid].append((sid, name, is_canonical))
        node_sql = f"SELECT n.node_id FROM node n JOIN structure s ON s.structure_id = n.structure_id {where}"
        self.children = defaultdict(list)
        self.roots = {}
        self.nodes = {}
        for row in reader.fetch(
            f"""SELECT n.node_id, n.structure_id, n.parent_id, n.position, n.kind, n.node_key, n.is_default, t.name,
                       n.numeric_equivalent, n.referenceability, n.is_segment_level_dibbur_hamatchil
                FROM node n JOIN structure s ON s.structure_id = n.structure_id
                LEFT JOIN term t ON t.term_id = n.term_id {where} ORDER BY n.parent_id NULLS FIRST, n.position""",
            params,
        ):
            node_id, sid, parent_id = row[0], row[1], row[2]
            self.nodes[node_id] = row
            if parent_id is None:
                self.roots[sid] = node_id
            else:
                self.children[parent_id].append(node_id)
        self.titles = defaultdict(list)
        for nid, language, text, is_primary, display_mode in reader.fetch(
            "SELECT node_id, language, title_text, is_primary, display_mode FROM title "
            f"WHERE node_id IN ({node_sql}) ORDER BY title_id",
            params,
        ):
            self.titles[nid].append((language, text, is_primary, display_mode))
        self.jagged = {}
        for row in reader.fetch(
            f"""SELECT j.node_id, j.depth, j.dibbur_hamatchil_regexes, j.toc_zoom, j.index_offsets_by_depth, j.lengths,
                       fw.title,
                       (SELECT ft.title_text FROM title ft WHERE ft.work_id = fw.work_id AND ft.language = 'he'
                        AND ft.is_primary ORDER BY ft.title_id LIMIT 1)
                FROM jagged_array_node j LEFT JOIN work fw ON fw.work_id = j.ref_lookup_first_work_id
                WHERE j.node_id IN ({node_sql})""",
            params,
        ):
            self.jagged[row[0]] = row[1:]
        self.levels = defaultdict(list)
        for nid, address_type, section_name, is_referenceable in reader.fetch(
            f"""SELECT l.node_id, l.address_type, sn.name, l.is_referenceable FROM node_level l
                JOIN section_name sn ON sn.section_name_id = l.section_name_id
                WHERE l.node_id IN ({node_sql}) ORDER BY l.node_id, l.level""",
            params,
        ):
            self.levels[nid].append((address_type, section_name, is_referenceable))
        self.templates = defaultdict(list)
        for nid, scope, slugs in reader.fetch(
            f"SELECT node_id, match_scope, term_slugs FROM match_template WHERE node_id IN ({node_sql}) "
            "ORDER BY node_id, position",
            params,
        ):
            self.templates[nid].append(_match_template(scope, slugs))
        self.mutations = defaultdict(list)
        for nid, op, inputs, outputs in reader.fetch(
            f"SELECT node_id, operation, input_terms, output_terms FROM ref_context_mutation "
            f"WHERE node_id IN ({node_sql}) ORDER BY node_id, position",
            params,
        ):
            self.mutations[nid].append(
                {"op": op, "input_terms": list(inputs or []), "output_terms": list(outputs or [])}
            )
        self.dictionary = {}
        for nid, lexicon, headword_map, first, last in reader.fetch(
            f"""SELECT d.node_id, l.name, d.headword_map, d.first_word, d.last_word
                FROM dictionary_node d JOIN lexicon l ON l.lexicon_id = d.lexicon_id
                WHERE d.node_id IN ({node_sql})""",
            params,
        ):
            self.dictionary[nid] = (lexicon, _json(headword_map), first, last)
        self.references = {}
        for row in reader.fetch(
            f"""SELECT r.node_id, r.target_node_id, r.start_address, r.end_address, r.address_number,
                       r.child_address_type, r.has_base_section_list, r.section_names, r.child_numbering
                FROM reference_node r WHERE r.node_id IN ({node_sql})""",
            params,
        ):
            self.references[row[0]] = row[1:]
        self._reference_refs(reader)

    def _reference_refs(self, reader):
        """Ref strings of the reference nodes: the stored target node and addresses, formatted (complete-model.md
        Decided 52; no placement is read). 1 statement: the target nodes with their ancestors, titles and levels."""
        from text_model.repository.addresses import AddressResolver, format_ref

        resolver = AddressResolver(reader.connection)
        namer = resolver._namer([r[0] for r in self.references.values()])
        reader.statements += resolver.queries
        self.namer = namer
        self.reference_refs = {}
        for nid, (target, start, end, *_rest) in self.references.items():
            title = namer.full_title(target)
            node = namer.nodes[target]
            self.reference_refs[nid] = title if start is None else format_ref(title, node["levels"], start, end)

    def segment_address_type(self, node_id):
        """The address type of the segment level of reference node `node_id`'s target node."""
        target = self.references.get(node_id, (None,))[0]
        levels = self.namer.nodes[target]["levels"] if target in self.namer.nodes else None
        return levels[-1] if levels else None


def _common(tree: _Tree, node_id, doc: dict, with_titles=True):
    (_, _, _, _, _, _, is_default, term_name, numeric_equivalent, referenceability, dh) = tree.nodes[node_id]
    if term_name is not None:
        doc["sharedTitle"] = term_name
    elif with_titles and node_id in tree.titles:
        doc["titles"] = _titles(tree.titles[node_id])
    if is_default:
        doc["default"] = True
    if numeric_equivalent is not None:
        doc["numeric_equivalent"] = numeric_equivalent
    if referenceability is not None:
        doc["referenceable"] = {"true": True, "false": False}.get(referenceability, referenceability)
    if dh:
        doc["isSegmentLevelDiburHamatchil"] = True
    if node_id in tree.templates:
        doc["match_templates"] = tree.templates[node_id]
    if node_id in tree.mutations:
        doc["ref_resolver_context_mutations"] = tree.mutations[node_id]
    return doc


def _schema_node(tree: _Tree, node_id, work_titles=None) -> dict:
    row = tree.nodes[node_id]
    kind, node_key = row[4], row[5]
    doc = {}
    is_root = row[2] is None
    _common(tree, node_id, doc, with_titles=not is_root)
    if is_root:
        doc["titles"] = work_titles
    if node_key is not None:
        # the loader suffixed a duplicate sibling key with "#<n>" (schema_walk); Mongo has the key itself
        doc["key"] = _DUPLICATE_KEY_SUFFIX.sub("", node_key)
    if kind == "schema":
        doc["nodeType"] = "SchemaNode"
    elif kind == "jagged_array":
        doc["nodeType"] = "JaggedArrayNode"
        depth, regexes, toc_zoom, offsets, lengths, first_work, first_work_he = tree.jagged[node_id]
        levels = tree.levels.get(node_id, [])
        doc["depth"] = depth
        doc["addressTypes"] = [at for at, _, _ in levels]
        doc["sectionNames"] = [sn for _, sn, _ in levels]
        if any(r is not None for _, _, r in levels):
            doc["referenceableSections"] = [r for _, _, r in levels]
        if regexes is not None:
            doc["diburHamatchilRegexes"] = list(regexes)
        if toc_zoom is not None:
            doc["toc_zoom"] = toc_zoom
        if offsets is not None:
            doc["index_offsets_by_depth"] = _json(offsets)
        if lengths is not None:
            doc["lengths"] = list(lengths)
        if first_work is not None:
            doc["checkFirst"] = {"en": first_work, "he": first_work_he}
    elif kind == "dictionary":
        doc["nodeType"] = "DictionaryNode"
        doc.pop("titles", None)
        lexicon, headword_map, first, last = tree.dictionary[node_id]
        doc["lexiconName"] = lexicon
        for key, value in (("firstWord", first), ("lastWord", last), ("headwordMap", headword_map)):
            if value is not None:
                doc[key] = value
    children = tree.children.get(node_id)
    if children:
        doc["nodes"] = [_schema_node(tree, c) for c in children]
    return doc


def _alt_node(tree: _Tree, node_id, is_root=False) -> dict:
    row = tree.nodes[node_id]
    doc = {}
    if row[4] == "reference":
        return _alt_leaf(tree, node_id)
    _common(tree, node_id, doc, with_titles=not is_root)
    if row[5] is not None:
        doc["key"] = row[5]
    if not is_root:
        doc["nodeType"] = "AltStructNode"
    doc["nodes"] = [_alt_node(tree, c) for c in tree.children.get(node_id, [])]
    return doc


def _alt_leaf(tree: _Tree, node_id) -> dict:
    doc = {"nodeType": "ArrayMapNode"}
    _common(tree, node_id, doc)
    referenceable = doc.pop("referenceable", None)
    if referenceable is False:
        doc["isMapReferenceable"] = False
    elif referenceable is not None:
        doc["referenceable"] = referenceable
    _target, _start, _end, _number, child_type, base_sections, section_names, numbering = tree.references.get(
        node_id, (None,) * 8
    )
    doc["wholeRef"] = tree.reference_refs.get(node_id)
    if base_sections:
        doc["includeSections"] = True
    if section_names is not None:
        doc["sectionNames"] = list(section_names)
    children = tree.children.get(node_id, [])
    if children:
        # a start-only leaf (complete-model.md Decided 49) has two levels: its items name their first segment
        start_only = section_names is not None and len(section_names) == 2
        doc["depth"] = 2 if start_only else 1
        doc["addressTypes"] = [child_type] if child_type is not None else []
        if start_only:
            doc["addressTypes"].append(tree.segment_address_type(children[0]))
        refs = []
        for c in children:
            position = tree.nodes[c][3]
            refs.extend([""] * (position - len(refs)))
            refs.append(tree.reference_refs.get(c))
        doc["refs"] = refs
        if any(tree.nodes[c][9] == "false" for c in children):
            doc["referenceableSections"] = [False]
        if numbering is not None:
            doc.update(_json(numbering))
    else:
        doc["depth"] = 0
        if numbering is not None:  # `startingAddress` / `addressTypes` of a leaf without items (Decided 54)
            doc.update(_json(numbering))
    return doc


def index_documents(reader: Reader | None = None, work_ids=None) -> list[dict]:
    """Whole index documents (top-level fields, `schema`, `alt_structs`) of all works, or of `work_ids`."""
    reader = reader or Reader()
    docs = index_top_documents(reader, work_ids)
    add_trees(reader, docs)
    return docs


def add_trees(reader: Reader, docs: list[dict]) -> list[dict]:
    """Add `schema` and `alt_structs` to top-level documents (from index_top_documents)."""
    if not docs:
        return docs
    work_titles = defaultdict(list)
    ids = [d["_work_id"] for d in docs if d["_work_id"] is not None]
    for wid, language, text, is_primary, display_mode in reader.fetch(
        "SELECT work_id, language, title_text, is_primary, display_mode FROM title WHERE work_id = ANY(%s) "
        "ORDER BY title_id",
        (ids,),
    ):
        work_titles[wid].append((language, text, is_primary, display_mode))
    tree = _Tree(reader, ids)
    for doc in docs:
        wid = doc.pop("_work_id")
        if wid is None:  # the Sheet index carries its schema
            continue
        alt = {}
        for sid, name, is_canonical in tree.structures.get(wid, []):
            root = tree.roots.get(sid)
            if root is None:
                continue
            if is_canonical:
                doc["schema"] = _schema_node(tree, root, _titles(work_titles.get(wid, [])))
            else:
                alt[name] = _alt_node(tree, root, is_root=True)
        if alt:
            doc["alt_structs"] = alt
    return docs
