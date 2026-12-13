"""External resources (domain `topics`, slice 6): MongoDB's `webpages`, `websites`, `manuscripts`,
`manuscript_pages`, `media`, `guide` and `passage` documents rebuilt from EXTERNAL_RESOURCE + RESOURCE_TARGET and
the subtype tables WEBPAGE, WEBSITE, MANUSCRIPT, MANUSCRIPT_PAGE, MEDIA, GUIDE, and from PASSAGE + ANCHOR +
MATCH_TEMPLATE (complete-model.md sections 5 and 6.1), for the existing classes.

Shapes (the reverse of text_model/migration/resources.py and links.py's passages):

* A target is formatted as a ref from its chunk or anchor (as for links), a sheet as `Sheet N`, an unresolved ref as
  written. The derived segment lists MongoDB stores (`expandedRefs`, `expanded_refs`, `ref_list`) are computed from
  the target's chunks.
* webpage: `url`, `title`, `description`, `refs` (targets in position order), `expandedRefs`, `lastUpdated`
  (`updated_at`, naive UTC as pymongo returns it), `linkerHits`, `authors`, `type`, `articleSource`. Only a sample of
  20,000 webpages is loaded locally (owner ruling, migration-runbook.md).
* website: `name`, `domains`, `is_whitelisted`, `linker_installed`, `lastUpdated` and the `policy` fields
  (`bad_urls`, `normalization_rules`, `title_branding`, `initial_title_branding`, `whitelist_selectors`,
  `exclude_from_tracking`). `num_webpages` is derived and not stored.
* manuscript / manuscript page: `slug`, `title`, `he_title`, `source`, `description`, `he_description`, `license`;
  `manuscript_slug`, `page_id`, `image_url`, `thumbnail_url`, `contained_refs`, `expanded_refs`.
* media: the columns under their API names, `ref` = [{sefaria_ref, start_time, end_time}] (times as the strings
  MongoDB held).
* guide: `ref` (the target of role `anchor`), `expanded_refs`, `questions`.
* passage: `full_ref` (the anchor), `ref_list` (the anchor's segment refs), `type`, `source`, `match_templates`.

`_id` is the integer `external_resource_id` (`passage_id`, `manuscript_id`, `website_id`): these collections keep no
Mongo id. Only the query shapes the code base sends are served; any other raises `UnsupportedQuery`, every write
`PostgresWriteNotImplemented`. Nothing here reads MongoDB.
"""

from __future__ import annotations

import datetime
from collections import defaultdict

from text_model.repository import library_docs
from text_model.repository.mongo_face import Cursor, UnsupportedQuery, matches
from text_model.repository.topics import TargetHits, _ReadOnly, expanded_of_unresolved, index_order

# A test-only hook (sefaria/tests/parity/resource_oracle.py). Empty in the application.
MONGO_FORMS: list = []


class RefTargetQuery(dict):
    """A MongoDB query on stored segment refs (`expanded_refs` / `ref.sefaria_ref` regexes) carrying the Ref it was
    built from: the face finds the resources through their targets."""

    def __init__(self, query: dict, oref):
        super().__init__(query)
        self.oref = oref


_TARGETS_SQL = """
SELECT rt.external_resource_id, rt.position, rt.chunk_id, rt.anchor_id, rt.sheet_id, rt.sheet_node_number,
       rt.unresolved_ref, rt.start_seconds, rt.end_seconds, rt.role, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id
FROM resource_target rt LEFT JOIN anchor a ON a.anchor_id = rt.anchor_id
WHERE rt.external_resource_id = ANY(%s)
ORDER BY rt.external_resource_id, rt.position
"""


class ResourceReader:
    def __init__(self, reader=None):
        self.reader = reader or library_docs.Reader()
        self._resolver = None

    @property
    def resolver(self):
        if self._resolver is None:
            from text_model.repository.addresses import AddressResolver

            self._resolver = AddressResolver(self.reader.connection)
        return self._resolver

    @property
    def statements(self) -> int:
        return self.reader.statements + (self._resolver.queries if self._resolver else 0)

    def fetch(self, sql, params=()):
        return self.reader.fetch(sql, params)

    def hits(self, kind, orefs, role=None) -> list[int]:
        ids = TargetHits(self.reader, self.resolver, kind).for_refs(orefs)
        if role is None or not ids:
            return ids
        keep = {
            i
            for (i,) in self.fetch(
                "SELECT DISTINCT external_resource_id FROM resource_target WHERE external_resource_id = ANY(%s) "
                "AND role = %s",
                (ids, role),
            )
        }
        return [i for i in ids if i in keep]

    def targets(self, ids, with_expanded=True) -> dict[int, list[dict]]:
        """{external_resource_id: [{position, ref, expanded, start, end, role}]} in position order."""
        from text_model.repository.links import ANCHOR_CHUNKS_SQL

        rows = self.fetch(_TARGETS_SQL, (list(ids),)) if ids else []
        chunk_ids, anchors = set(), {}
        for r in rows:
            if r[2] is not None:
                chunk_ids.add(r[2])
            elif r[3] is not None:
                anchors[r[3]] = (r[3], r[10], r[11], r[12], r[13])
        covered = defaultdict(list)
        if anchors and with_expanded:
            ranges = sorted(a for a, v in anchors.items() if v[1] != "node")
            nodes = sorted(a for a, v in anchors.items() if v[1] == "node")
            for anchor_id, chunk_id, _o in sorted(
                self.fetch(ANCHOR_CHUNKS_SQL, {"ranges": ranges, "nodes": nodes}), key=lambda x: (x[0], x[2])
            ):
                covered[anchor_id].append(chunk_id)
            chunk_ids |= {c for cs in covered.values() for c in cs}
        names, anchor_names = (
            self.resolver.refs_for(sorted(chunk_ids), anchors.values()) if chunk_ids or anchors else ({}, {})
        )
        out = defaultdict(list)
        for rid, pos, chunk, anchor, sheet, node, unresolved, s, e, role, *_ in rows:
            if chunk is not None:
                ref = names.get(chunk)
                expanded = [ref] if ref else []
            elif anchor is not None:
                ref = anchor_names.get(anchor)
                expanded = [names[c] for c in covered.get(anchor, []) if names.get(c)]
            elif sheet is not None:
                ref = f"Sheet {sheet}" if node is None else f"Sheet {sheet}:{node}"
                expanded = [ref]
            else:
                ref = unresolved
                expanded = expanded_of_unresolved(unresolved) if with_expanded else []
            out[rid].append({"position": pos, "ref": ref, "expanded": expanded, "start": s, "end": e, "role": role})
        return out


def _naive_utc(value):
    if isinstance(value, datetime.datetime) and value.tzinfo is not None:
        return value.astimezone(datetime.UTC).replace(tzinfo=None)
    return value


def _seconds(value):
    return None if value is None else str(value)


def _flat(targets):
    return [x for t in targets for x in t["expanded"]]


# ---------------------------------------------------------------------------------------------------------------------
# documents
# ---------------------------------------------------------------------------------------------------------------------


def webpage_documents(rr: ResourceReader, where: str, params) -> list[dict]:
    rows = rr.fetch(
        "SELECT external_resource_id, url, title, description, updated_at, linker_hits, authors, type, article_source "
        f"FROM webpage WHERE {where} ORDER BY external_resource_id",
        params,
    )
    targets = rr.targets([r[0] for r in rows])
    out = []
    for rid, url, title, description, updated, hits, authors, wtype, source in rows:
        ts = targets.get(rid, [])
        doc = {"_id": rid, "url": url, "title": title, "refs": [t["ref"] for t in ts], "expandedRefs": _flat(ts)}
        for key, value in (
            ("lastUpdated", _naive_utc(updated)),
            ("description", description),
            ("linkerHits", hits),
            ("authors", authors),
            ("type", wtype),
            ("articleSource", source),
        ):
            if value is not None:
                doc[key] = value
        out.append(doc)
    return out


def website_documents(reader) -> list[dict]:
    out = []
    for wid, name, domains, allow, linker, policy, updated in reader.fetch(
        "SELECT website_id, name, domains, is_allowlisted, is_linker_installed, policy, updated_at FROM website "
        "ORDER BY website_id"
    ):
        doc = {"_id": wid, "name": name, "domains": domains}
        if allow is not None:
            doc["is_whitelisted"] = allow
        if linker is not None:
            doc["linker_installed"] = linker
        policy = policy or {}
        for key in ("bad_urls", "normalization_rules"):
            if key in policy:
                doc[key] = policy[key]
        doc.update(policy.get("branding", {}))
        doc.update(policy.get("selectors", {}))
        if updated is not None:
            doc["lastUpdated"] = _naive_utc(updated)
        out.append(doc)
    return out


def manuscript_documents(reader) -> list[dict]:
    out = []
    for mid, slug, title, title_he, source, desc, desc_he, lic in reader.fetch(
        "SELECT manuscript_id, slug, title, title_he, source_name, description, description_he, license "
        "FROM manuscript ORDER BY manuscript_id"
    ):
        doc = {"_id": mid, "slug": slug}
        for key, value in (
            ("title", title),
            ("he_title", title_he),
            ("source", source),
            ("description", desc),
            ("he_description", desc_he),
            ("license", lic),
        ):
            if value is not None:
                doc[key] = value
        out.append(doc)
    return out


def manuscript_page_documents(rr: ResourceReader, where: str, params) -> list[dict]:
    rows = rr.fetch(
        "SELECT p.external_resource_id, m.slug, p.page_key, p.image_url, p.thumbnail_url "
        f"FROM manuscript_page p JOIN manuscript m USING (manuscript_id) WHERE {where} ORDER BY p.external_resource_id",
        params,
    )
    targets = rr.targets([r[0] for r in rows])
    out = []
    for rid, slug, page, image, thumb in rows:
        ts = targets.get(rid, [])
        doc = {
            "_id": rid,
            "manuscript_slug": slug,
            "page_id": page,
            "image_url": image,
            "thumbnail_url": thumb,
            "contained_refs": [t["ref"] for t in ts],
            "expanded_refs": _flat(ts),
        }
        out.append(doc)
    return out


def media_documents(rr: ResourceReader, where: str, params) -> list[dict]:
    rows = rr.fetch(
        "SELECT external_resource_id, media_url, media_type, source_name, source_name_he, source_site_url, license, "
        f"description, description_he FROM media WHERE {where} ORDER BY external_resource_id",
        params,
    )
    targets = rr.targets([r[0] for r in rows], with_expanded=False)
    out = []
    for rid, url, mtype, source, source_he, site, lic, desc, desc_he in rows:
        doc = {
            "_id": rid,
            "media_url": url,
            "source_he": source_he,
            "source": source,
            "media_type": mtype,
            "ref": [
                {"sefaria_ref": t["ref"], "start_time": _seconds(t["start"]), "end_time": _seconds(t["end"])}
                for t in targets.get(rid, [])
            ],
            "license": lic,
            "source_site": site,
            "description": desc,
            "description_he": desc_he,
        }
        out.append(doc)
    return out


def guide_documents(rr: ResourceReader, where: str, params) -> list[dict]:
    rows = rr.fetch(
        f"SELECT external_resource_id, questions FROM guide WHERE {where} ORDER BY external_resource_id", params
    )
    targets = rr.targets([r[0] for r in rows])
    out = []
    for rid, questions in rows:
        anchor = next((t for t in targets.get(rid, []) if t["role"] == "anchor"), None)
        out.append(
            {
                "_id": rid,
                "ref": anchor["ref"] if anchor else None,
                "expanded_refs": anchor["expanded"] if anchor else [],
                "questions": questions,
            }
        )
    return out


_PASSAGE_SQL = """
SELECT p.passage_id, p.type, p.source_name, a.anchor_id, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id
FROM passage p JOIN anchor a ON a.anchor_id = p.anchor_id
WHERE {where} ORDER BY p.passage_id
"""


def passage_documents(rr: ResourceReader, where: str, params) -> list[dict]:
    from text_model.repository.links import ANCHOR_CHUNKS_SQL

    rows = rr.fetch(_PASSAGE_SQL.format(where=where), params)
    if not rows:
        return []
    anchors = {r[3]: tuple(r[3:8]) for r in rows}
    ranges = sorted(a for a, v in anchors.items() if v[1] != "node")
    nodes = sorted(a for a, v in anchors.items() if v[1] == "node")
    covered = defaultdict(list)
    for anchor_id, chunk_id, _o in sorted(
        rr.fetch(ANCHOR_CHUNKS_SQL, {"ranges": ranges, "nodes": nodes}), key=lambda x: (x[0], x[2])
    ):
        covered[anchor_id].append(chunk_id)
    chunk_ids = sorted({c for cs in covered.values() for c in cs})
    names, anchor_names = rr.resolver.refs_for(chunk_ids, anchors.values())
    templates = defaultdict(list)
    for pid, scope, slugs in rr.fetch(
        "SELECT passage_id, match_scope, term_slugs FROM match_template WHERE passage_id = ANY(%s) "
        "ORDER BY passage_id, position",
        ([r[0] for r in rows],),
    ):
        t = {"term_slugs": slugs}
        if scope is not None:
            t["scope"] = scope
        templates[pid].append(t)
    out = []
    for pid, ptype, source, anchor_id, *_ in rows:
        doc = {
            "_id": pid,
            "full_ref": anchor_names.get(anchor_id),
            "type": ptype,
            "ref_list": [names[c] for c in covered.get(anchor_id, []) if names.get(c)],
        }
        if source is not None:
            doc["source"] = source
        if pid in templates:
            doc["match_templates"] = templates[pid]
        out.append(doc)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# collections
# ---------------------------------------------------------------------------------------------------------------------


def _ids(cond):
    if isinstance(cond, dict) and set(cond) == {"$in"}:
        return list(cond["$in"])
    return [cond]


def _refs_of_strings(trefs):
    from sefaria.model.text import Ref

    out = []
    for tref in trefs:
        try:
            out.append(Ref(tref))
        except Exception:  # noqa: BLE001 -- MongoDB matches nothing for a string that is no ref
            continue
    return out


class _ResourceCollection(_ReadOnly):
    kind = None
    expanded_field = None
    role = None

    def build(self, rr, where, params):
        raise NotImplementedError

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"{self.name} query {query!r} is not supported on Postgres")
        rr = ResourceReader()
        plain = dict(query)
        if isinstance(query, RefTargetQuery):
            ids = rr.hits(self.kind, [query.oref], self.role)
            plain = {k: v for k, v in query.items() if k != "$or"}
            docs = self.build(rr, "external_resource_id = ANY(%s)", (ids,)) if ids else []
        elif isinstance(query.get(self.expanded_field), dict) and set(query[self.expanded_field]) == {"$in"}:
            ids = rr.hits(self.kind, _refs_of_strings(query[self.expanded_field]["$in"]), self.role)
            plain.pop(self.expanded_field)
            docs = self.build(rr, "external_resource_id = ANY(%s)", (ids,)) if ids else []
        elif "_id" in query:
            docs = self.build(
                rr, "external_resource_id = ANY(%s)", ([i for i in _ids(query["_id"]) if isinstance(i, int)],)
            )
        else:
            docs = self.pinned(rr, query)
        docs = [d for d in docs if matches(d, plain)]
        if isinstance(query, RefTargetQuery) or self.expanded_field in query:
            docs = index_order(docs, self.indexed_values, query)
        for hook in MONGO_FORMS:
            docs = hook.documents(self.name, query, docs)
        return docs

    def indexed_values(self, doc):
        return doc.get(self.expanded_field, [])

    def pinned(self, rr, query):
        raise UnsupportedQuery(f"{self.name} query {query!r} is not supported on Postgres")


class WebPagesCursor(Cursor):
    """Every webpage (`WebPageSet()`, paged by the webpages cron job with `skip` / `limit`): the page is cut in the
    statement, in id order, so a page of 500 builds 500 documents."""

    def _materialize(self, with_trees=True):
        if self._docs is None and not self._query and not self._sort and not MONGO_FORMS:
            window = "SELECT external_resource_id FROM webpage ORDER BY external_resource_id OFFSET %s"
            params = [self._skip]
            if self._limit:
                window += " LIMIT %s"
                params.append(self._limit)
            docs = webpage_documents(ResourceReader(), f"external_resource_id IN ({window})", tuple(params))
            from text_model.repository.mongo_face import _project

            self._docs = [_project(d, self._proj) for d in docs]
        return super()._materialize(with_trees)


class WebPagesCollection(_ResourceCollection):
    name, kind, expanded_field = "webpages", "webpage", "expandedRefs"

    def build(self, rr, where, params):
        return webpage_documents(rr, where, params)

    def find(self, query=None, projection=None):
        return WebPagesCursor(self, query, projection)

    def count_fast(self, query):
        if not query and not MONGO_FORMS:
            return library_docs.Reader().fetch("SELECT count(*) FROM webpage")[0][0]
        return None

    def pinned(self, rr, query):
        if not query:
            return webpage_documents(rr, "TRUE", ())
        url = query.get("url")
        if isinstance(url, str):
            return webpage_documents(rr, "md5(url) = md5(%s) AND url = %s", (url, url))
        if isinstance(url, dict) and set(url) == {"$regex"} and isinstance(url["$regex"], str):
            # the pages of a website's domains (WebSite.get_num_webpages, the linker-activity check): candidates by
            # the database's regular expression, then MongoDB's own condition on the documents
            return webpage_documents(rr, "url ~ %s", (url["$regex"],))
        raise UnsupportedQuery(f"webpages query {query!r} is not supported on Postgres")


class ManuscriptPagesCollection(_ResourceCollection):
    name, kind, expanded_field = "manuscript_pages", "manuscript_page", "expanded_refs"

    def build(self, rr, where, params):
        return manuscript_page_documents(rr, where.replace("external_resource_id", "p.external_resource_id"), params)

    def pinned(self, rr, query):
        slug = query.get("manuscript_slug")
        if isinstance(slug, str):
            return manuscript_page_documents(rr, "m.slug = %s", (slug,))
        if "manuscript_id" in query:
            # ManuscriptPage._pre_save's duplicate check names `manuscript_id`, a field no page document has: MongoDB
            # matches nothing, and so does this
            return []
        raise UnsupportedQuery(f"manuscript_pages query {query!r} is not supported on Postgres")


class MediaCollection(_ResourceCollection):
    name, kind, expanded_field = "media", "media", "ref.sefaria_ref"

    def indexed_values(self, doc):
        return [r.get("sefaria_ref") for r in doc.get("ref", [])]

    def build(self, rr, where, params):
        return media_documents(rr, where, params)


class GuideCollection(_ResourceCollection):
    name, kind, expanded_field, role = "guide", "guide", "expanded_refs", "anchor"

    def build(self, rr, where, params):
        return guide_documents(rr, where, params)

    def pinned(self, rr, query):
        ref = query.get("ref")
        if isinstance(ref, str):
            ids = rr.hits(self.kind, _refs_of_strings([ref]), self.role)
            return guide_documents(rr, "external_resource_id = ANY(%s)", (ids,)) if ids else []
        raise UnsupportedQuery(f"guide query {query!r} is not supported on Postgres")


class PassageCollection(_ResourceCollection):
    name = "passage"

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        rr = ResourceReader()
        ref = query.get("ref_list")
        if isinstance(ref, str):
            # the passages whose anchor covers the segment: anchors are range anchors of passages
            orefs = _refs_of_strings([ref])
            if not orefs:
                return []
            addr = rr.resolver.resolve(orefs[0])
            if not addr.ok or not addr.placements:
                return []
            ordinals = [p.ordinal for p in addr.placements]
            docs = passage_documents(
                rr,
                "a.structure_id = %s AND a.ordinal_range && int8range(%s, %s, '[]')",
                (addr.structure_id, min(ordinals), max(ordinals)),
            )
        elif "_id" in query:
            docs = passage_documents(
                rr, "p.passage_id = ANY(%s)", ([i for i in _ids(query["_id"]) if isinstance(i, int)],)
            )
        elif isinstance(query.get("full_ref"), str):
            orefs = _refs_of_strings([query["full_ref"]])
            addr = rr.resolver.resolve(orefs[0]) if orefs else None
            if addr is None or not addr.ok or not addr.placements:
                return []
            docs = passage_documents(
                rr, "a.start_chunk_id = %s AND a.end_chunk_id = %s", (addr.start_chunk_id, addr.end_chunk_id)
            )
        elif isinstance(query.get("full_ref"), dict) and _title_literal(query["full_ref"]) is not None:
            # the passages of a work (`^<title> \d`, the pgvector embedding job): candidates by the works the
            # literal start of the pattern can name, then MongoDB's own condition on the documents
            stem = _title_literal(query["full_ref"])
            docs = passage_documents(
                rr,
                "a.structure_id IN (SELECT s.structure_id FROM structure s JOIN work w USING (work_id) "
                "WHERE left(%s, length(w.title)) = w.title OR left(w.title, length(%s)) = %s)",
                (stem, stem, stem),
            )
        elif query == {"match_templates": {"$exists": True}}:  # the linker's passages (library boot)
            docs = passage_documents(
                rr, "EXISTS (SELECT 1 FROM match_template m WHERE m.passage_id = p.passage_id)", ()
            )
        else:
            raise UnsupportedQuery(f"passage query {query!r} is not supported on Postgres")
        docs = [d for d in docs if matches(d, query)]
        for hook in MONGO_FORMS:
            docs = hook.documents(self.name, query, docs)
        return docs


def _title_literal(cond):
    """The literal text a `$regex` condition is anchored by (`^<title>...`), without trailing separators, or None."""
    import re

    if set(cond) - {"$regex", "$options"} or not isinstance(cond.get("$regex"), str):
        return None
    m = re.match(r"\^((?:[^\\.^$*+?()\[\]{}|]|\\.)+)", cond["$regex"])
    if not m:
        return None
    return re.sub(r"\\(.)", r"\1", m.group(1)).rstrip(" ,:.") or None


class _WholeResource(_ReadOnly):
    builder = None

    def find_documents(self, query, with_trees=True):
        query = query if query is not None else {}
        if not isinstance(query, dict):
            raise UnsupportedQuery(f"{self.name} query {query!r} is not supported on Postgres")
        docs = [d for d in type(self).builder(library_docs.Reader()) if matches(d, query)]
        for hook in MONGO_FORMS:
            docs = hook.documents(self.name, query, docs)
        return docs


class WebSitesCollection(_WholeResource):
    name = "websites"
    builder = staticmethod(website_documents)


class ManuscriptsCollection(_WholeResource):
    name = "manuscripts"
    builder = staticmethod(manuscript_documents)


# ---------------------------------------------------------------------------------------------------------------------
# the webpage maintenance jobs (sefaria/model/webpage.py: clean_webpages, webpages_stats; Decided 64)
# ---------------------------------------------------------------------------------------------------------------------


def webpage_ids_to_clean(url_pattern: str, title_pattern: str) -> list[int]:
    """The ids of the webpages `clean_webpages` deletes: a URL or a title matching the exclusion patterns, or no ref
    at all. The patterns are the model's own (Python `re`, as `WebPage.should_be_excluded` applies them), evaluated
    here on (id, url, title) rows read with a server-side cursor, so no document is built."""
    import re

    url_rx, title_rx = re.compile(url_pattern), re.compile(title_pattern)
    conn = library_docs._connection()
    out = []
    with conn.cursor() as cur:
        cur.execute(
            "SELECT w.external_resource_id, w.url, w.title, NOT EXISTS (SELECT 1 FROM resource_target rt "
            "WHERE rt.external_resource_id = w.external_resource_id) FROM webpage w ORDER BY w.external_resource_id"
        )
        while True:
            rows = cur.fetchmany(20000)
            if not rows:
                break
            for rid, url, title, no_refs in rows:
                if no_refs or url_rx.search(url or "") or title_rx.search(title or ""):
                    out.append(rid)
    return out


def webpage_stats() -> tuple:
    """`webpages_stats` on Postgres: (number of pages, number of distinct targets the pages point at, {age in whole
    years: pages}). MongoDB counts distinct ref strings as written; here two spellings of one ref are one target."""
    reader = library_docs.Reader()
    total = reader.fetch("SELECT count(*) FROM webpage")[0][0]
    links = reader.fetch(
        "SELECT count(*) FROM (SELECT DISTINCT rt.chunk_id, rt.anchor_id, rt.unresolved_ref FROM resource_target rt "
        "JOIN webpage w USING (external_resource_id)) t"
    )[0][0]
    years = reader.fetch(
        "SELECT floor(extract(epoch FROM (now() - updated_at)) / 86400 / 365.0)::int, count(*) FROM webpage "
        "WHERE updated_at IS NOT NULL GROUP BY 1"
    )
    return total, links, dict(years)


def collection_for(name: str):
    return {
        "webpages": WebPagesCollection,
        "websites": WebSitesCollection,
        "manuscripts": ManuscriptsCollection,
        "manuscript_pages": ManuscriptPagesCollection,
        "media": MediaCollection,
        "guide": GuideCollection,
        "passage": PassageCollection,
    }[name]()
