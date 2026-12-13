"""
The topics oracle of the parity suites (sefaria/tests/parity/oracles.py, `topics_decided_differences`): a failing case
is recomputed on Postgres with the decided differences and the loader's data losses of the topics domain (topics,
ref-topic links, the external resources of slice 6) and of the lexicon domain (slice 7) switched back
to MongoDB's values, document by document and field by field, each only where the Postgres value is exactly what the
decision makes of the MongoDB value. If that reproduces the snapshot, the difference is explained, and the per-rule
counts are logged with the case.

Test-only and read-only: it pushes an object onto `text_model.repository.topics.MONGO_FORMS` (empty in the
application) and reads MongoDB with the query the call site would have sent there. Ref-topic links are matched by
their Mongo id (REF_TOPIC_LINK.public_id); intra-topic links, which keep no Mongo id, by their content.

The rules (names as logged; reasons in RULES):
"""

from __future__ import annotations

import contextlib
import json
from collections import Counter
from functools import lru_cache

RULES = {
    "ref_topic_links_dropped_by_ruling": "Loader data loss (load_ref_topic_links.md, T1): the 311 ref-topic links whose "
    "`toTopic` is no topic (`menasseh-(son-of-jacob)`, `zipporah`, ...) were not loaded (TOPIC is NOT NULL). Accepted "
    "only for a MongoDB link whose `toTopic` is not a topic on Postgres and that Postgres does not return.",
    "topic_link_end_not_a_topic": "Loader data loss (load_topics.md, `topic_link_from/to_topic_missing`, 79 links): an "
    "intra-topic link end naming no topic was loaded as null. Accepted only where MongoDB's slug is not a topic on "
    "Postgres.",
    "ref_topic_link_ref_written_form": "A ref-topic link's ref is built from its chunk or anchor (complete-model.md 4.1, "
    "as for links): MongoDB's stored string may use an older title (`Bereishit Rabbah`, renamed since) or a range "
    "clamped to text. Accepted only when MongoDB's ref resolves on Postgres to exactly the chunks of the target.",
    "ref_topic_link_expanded_refs_not_stored": "`expandedRefs` is not migrated (load_ref_topic_links.md): computed from "
    "the target's chunks, while MongoDB's was stored when the link was saved (stale for 15 refs whose text changed "
    "shape, and it lists segments without text). Accepted on a link whose target is the same.",
    "ref_topic_links_expanded_refs_gap": "A ref finds its ref-topic links through the target (the stated ref), not "
    "through MongoDB's stored `expandedRefs`. A link only one side returns is accepted when its stored `expandedRefs` "
    "and the chunks of its target disagree about the queried ref.",
    "char_level_edition_not_found": "Loader data loss (`charleveldata_edition_not_found`, 5,909 links): the "
    "charLevelData version title names no migrated version, so `versionTitle`/`language` cannot be served.",
    "char_offsets_equivalent": "Decided 46 (offsets stored as plain-text offsets): a fresh link's offsets come back as "
    "the HTML positions of the same plain text; when MongoDB's span starts or ends at a tag, the positions on the other "
    "side of the tag are chosen (16 of 491 in the load report's comparison). Accepted only when both spans hold the "
    "same plain text.",
    "char_level_text_plain_form": "Decided 46: `matched_text` keeps the plain form of MongoDB's `charLevelData.text`; "
    "for a link whose offsets are stale or were not converted, the HTML of the original text cannot be rebuilt. "
    "Accepted only when the plain forms are equal.",
    "topic_empty_description_vs_missing": "TOPIC keeps the description and category description as columns per "
    "language: an empty `{}` and an absent field are the same (both mean 'no description'; `Topic.has_description` and "
    "every reader use getattr with a default).",
    "topic_property_forms": "Loader normalisations (load_topics.md): `properties.*.data_source` read as `dataSource` "
    "(111), person years stored as strings cast to integers (71).",
    "topic_title_flag_forms": "Loader normalisations (load_topics.md): the misspelled title flag `transliteratoin` "
    "(1 title) is not kept; `primary: 'true'` is read as true (1).",
    "intra_link_id_not_stored": "TOPIC_LINK keeps no Mongo id: the integer link id is served as `_id`.",
    "resource_ref_written_form": "Slice 6 resources: a target's ref is formatted from its chunk or anchor "
    "(complete-model.md 4.1): MongoDB's stored `contained_refs` / `sefaria_ref` / guide `ref` / passage `full_ref` may "
    "name the same text in another form (`Mishnah Berakhot 1:1-5` for the whole chapter). Accepted only when it "
    "resolves on Postgres to exactly the target's chunks.",
    "resource_expanded_refs_not_stored": "The segment lists MongoDB stores (`expanded_refs`, `expandedRefs`, "
    "`ref_list`) are not migrated: computed from the target's chunks. Accepted on a resource whose targets are the "
    "same.",
    "webpage_not_in_loaded_sample": "Owner ruling (migration-runbook.md): only a sample of 20,000 of the 1.57M webpages "
    "is loaded locally. Accepted only for a MongoDB webpage whose URL is not in WEBPAGE.",
    "resource_set_order": "A resource set has no sort: MongoDB's order is that of its index scan, not data.",
    "lexicon_entry_rid_not_stored": "complete-model.md section 3 'Not migrated': entry `rid` (replaced by the "
    "placement position).",
    "lexicon_entry_chain_from_position": "complete-model.md section 3: `prev_hw` / `next_hw` are not migrated; they are "
    "the neighbours by position (`rid` order), which differs from MongoDB's chain at Klein's 2 defective entries "
    "(lexicon_entries.md), and entries without a position (no chunk) have none.",
    "ref_topic_link_empty_curated_primacy": "Loader data loss (ref_topic_links.split_order): an empty "
    "`order.curatedPrimacy` (`{}`) maps to no curated-rank column and is not kept in `ranking_scores`. Accepted only "
    "for an empty dict; every reader takes `.get(lang, 0)` from it.",
    "topic_link_end_via_old_slug": "Loader decision (load_topics.md, `topic_link_*_topic_via_old_slug`, 1 link): an "
    "intra-topic link end naming a slug that is no topic but is another topic's `_old_slug` (`law`) points at that "
    "topic. MongoDB skips the end (no such topic), so the topic table of contents also differs: `laws` is listed. "
    "Accepted only where the Postgres end is exactly the topic carrying that old slug.",
    "topic_toc_link_order": "The topic table of contents walks `displays-under` links in the order MongoDB returns "
    "them (index scan: insertion order, which Postgres does not keep; 19 of 41 parents differ from Mongo id order), "
    "and the order decides sibling order among equal `displayOrder` and under which parent a topic listed twice is "
    "expanded. Proved by rebuilding the table of contents with the links in MongoDB's order.",
    "lexicon_entry_set_order": "`LexiconEntrySet` sorts by Mongo `_id`; LEXICON_ENTRY keeps the position (`rid` order) "
    "and its ids follow it, so a dictionary's entries walk in `rid` order (complete-model.md section 3); `_id` and "
    "`rid` order differ for some entries (lexicon_entries.md). Counted as `resource_set_order`.",
    "topic_link_set_order": "A link set has no sort: MongoDB's natural order is not data. Postgres serves ref-topic "
    "links in Mongo id order and intra-topic links in load order; the same links in another order.",
}
__doc__ += "\n".join(f"\n* `{k}`: {v}" for k, v in RULES.items())

LAST_COUNTS: list = []


def _pg_fetch(sql, params=()):
    from text_model.repository.library_docs import _connection

    with _connection().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


@lru_cache(maxsize=1)
def _pg_slugs() -> frozenset:
    return frozenset(s for (s,) in _pg_fetch("SELECT slug FROM django_topics_topic"))


@lru_cache(maxsize=20000)
def _chunks_of(tref: str):
    """The chunk ids Postgres has for `tref`, or None when it does not resolve."""
    from sefaria.model import Ref
    from text_model.repository.addresses import AddressResolver
    from text_model.repository.library_docs import _connection

    try:
        oref = Ref(tref)
    except Exception:  # noqa: BLE001 -- an unparseable ref names nothing
        return None
    addr = AddressResolver(_connection()).resolve(oref)
    return tuple(addr.chunk_ids) if addr.ok else None


@lru_cache(maxsize=1)
def _old_slugs() -> dict:
    return dict(
        _pg_fetch(
            "SELECT a.value, t.slug FROM topic_alt_id a JOIN django_topics_topic t USING (topic_id) "
            "WHERE a.scheme = '_old_slug'"
        )
    )


def _old_slug_target(slug):
    """What the loader made of a link end naming no topic: the topic whose `_old_slug` it is, else null."""
    return _old_slugs().get(slug)


def _plain(html):
    from text_model.migration.offsets import strip_tags_plain

    return strip_tags_plain(html) if isinstance(html, str) else html


def _key(doc) -> str:
    return json.dumps({k: v for k, v in doc.items() if k != "_id"}, sort_keys=True, default=str)


class MongoTopicForms:
    def __init__(self):
        self.counts = Counter()

    # ---- topics -------------------------------------------------------------------------------------------------

    def topic_documents(self, query, docs):
        from sefaria.system.database import db

        mongo = {d["slug"]: d for d in db.topics.find({"slug": {"$in": [d["slug"] for d in docs]}})}
        out = [self._topic(mongo[d["slug"]], d) if d["slug"] in mongo else d for d in docs]
        if len(out) > 1 and isinstance(query, dict):
            # a topic set has no sort: MongoDB's order (that of its index or table scan) is not data and Postgres
            # serves topic id order; callers that walk the set (the table of contents) see it
            order = {d["slug"]: i for i, d in enumerate(db.topics.find(dict(query), {"slug": 1}))}
            ranked = sorted(out, key=lambda d: order.get(d["slug"], len(order)))
            if ranked != out:
                self.counts["topic_link_set_order"] += 1
                out = ranked
        return out

    def _topic(self, m, p):
        out = dict(p)
        out["_id"] = m["_id"]
        for key in ("description", "categoryDescription"):
            mv, pv = m.get(key, "<absent>"), p.get(key, "<absent>")
            if mv != pv and {json.dumps(mv), json.dumps(pv)} <= {'"<absent>"', "{}"}:
                if mv == "<absent>":
                    out.pop(key, None)
                else:
                    out[key] = mv
                self.counts["topic_empty_description_vs_missing"] += 1
        mp, pp = m.get("properties"), p.get("properties")
        if isinstance(mp, dict) and isinstance(pp, dict) and mp != pp:
            fixed = dict(pp)
            for k, mv in mp.items():
                pv = pp.get(k)
                if mv == pv or not isinstance(mv, dict) or not isinstance(pv, dict):
                    continue
                norm = dict(mv)
                if "data_source" in norm:
                    norm["dataSource"] = norm.pop("data_source")
                if isinstance(norm.get("value"), str) and k in ("birthYear", "deathYear"):
                    try:
                        norm["value"] = int(norm["value"].strip())
                    except ValueError:
                        pass
                if norm == pv:
                    fixed[k] = mv
                    self.counts["topic_property_forms"] += 1
            out["properties"] = fixed
        mt, pt = m.get("titles"), p.get("titles")
        if isinstance(mt, list) and isinstance(pt, list) and mt != pt and len(mt) == len(pt):
            fixed = []
            for a, b in zip(mt, pt):
                norm = {k: v for k, v in a.items() if k != "transliteratoin"}
                if norm.get("primary") == "true":
                    norm["primary"] = True
                if a != b and norm == b:
                    fixed.append(a)
                    self.counts["topic_title_flag_forms"] += 1
                else:
                    fixed.append(b)
            out["titles"] = fixed
        return out

    # ---- topic links --------------------------------------------------------------------------------------------

    def documents(self, query, docs):
        from bson import ObjectId

        from sefaria.system.database import db

        mongo_docs = list(db.topic_links.find(dict(query)))
        pg_ref = {str(d["_id"]): d for d in docs if isinstance(d.get("_id"), ObjectId)}
        pg_intra = [d for d in docs if d.get("class") == "intraTopic"]
        out = []
        returned = set()
        intra_pool = {}
        for d in pg_intra:
            intra_pool.setdefault(_key(d), []).append(d)
        pg_position = {id(d): i for i, d in enumerate(pg_intra)}
        intra_seen = []
        for m in mongo_docs:
            if m.get("class") == "refTopic":
                p = pg_ref.get(str(m["_id"]))
                if p is not None:
                    out.append(self._ref_link(m, p))
                    returned.add(str(m["_id"]))
                elif m.get("toTopic") not in _pg_slugs():
                    out.append(m)
                    self.counts["ref_topic_links_dropped_by_ruling"] += 1
                elif self._gap(m, query):
                    out.append(m)
                    self.counts["ref_topic_links_expanded_refs_gap"] += 1
            else:
                cand = dict(m)
                for end in ("fromTopic", "toTopic"):
                    if cand.get(end) is not None and cand[end] not in _pg_slugs():
                        cand[end] = _old_slug_target(cand[end])
                hits = intra_pool.get(_key(cand))
                if hits:
                    intra_seen.append(pg_position[id(hits.pop(0))])
                    out.append(m)
                    self.counts["intra_link_id_not_stored"] += 1
                    if cand != m:
                        if any(cand.get(e) is not None and cand.get(e) != m.get(e) for e in ("fromTopic", "toTopic")):
                            self.counts["topic_link_end_via_old_slug"] += 1
                        else:
                            self.counts["topic_link_end_not_a_topic"] += 1
        for d in docs:
            if isinstance(d.get("_id"), ObjectId) and str(d["_id"]) not in returned:
                m = db.topic_links.find_one({"_id": d["_id"]})
                if m is not None and self._gap(m, query, pg_doc=d):
                    self.counts["ref_topic_links_expanded_refs_gap"] += 1
                    continue
                out.append(d)
        pg_order = [str(d["_id"]) for d in docs if isinstance(d.get("_id"), ObjectId)]
        mongo_order = [str(m["_id"]) for m in mongo_docs if str(m["_id"]) in returned]
        if [x for x in pg_order if x in returned] != mongo_order:
            self.counts["topic_link_set_order"] += 1
        if intra_seen != sorted(intra_seen):
            self.counts["topic_link_set_order"] += 1
        for leftovers in intra_pool.values():
            for d in leftovers:
                if self._via_old_slug(d):
                    self.counts["topic_link_end_via_old_slug"] += 1
                    continue
                out.append(d)  # not explained: it stays, and the case fails
        return out

    @staticmethod
    def _via_old_slug(d) -> bool:
        """A Postgres intra-topic link that MongoDB holds with an end named by that topic's old slug."""
        from sefaria.system.database import db

        reverse = {}
        for old, new in _old_slugs().items():
            reverse.setdefault(new, []).append(old)
        ends = {e: [d.get(e)] + reverse.get(d.get(e), []) for e in ("fromTopic", "toTopic")}
        if all(len(v) == 1 for v in ends.values()):
            return False
        for f in ends["fromTopic"]:
            for t in ends["toTopic"]:
                if (f, t) != (d.get("fromTopic"), d.get("toTopic")) and db.topic_links.find_one(
                    {"class": "intraTopic", "linkType": d.get("linkType"), "fromTopic": f, "toTopic": t}
                ):
                    return True
        return False

    def _gap(self, m, query, pg_doc=None) -> bool:
        """The stored `expandedRefs` and the target's chunks disagree about the query's refs."""
        import re

        patterns = []
        for clause in query.get("$or", []) if isinstance(query, dict) else []:
            cond = clause.get("expandedRefs") if isinstance(clause, dict) else None
            if isinstance(cond, dict) and "$regex" in cond:
                patterns.append(re.compile(cond["$regex"]))
        values = None
        cond = query.get("expandedRefs") if isinstance(query, dict) else None
        if isinstance(cond, dict) and "$in" in cond:
            values = set(cond["$in"])

        def hit(refs):
            if values is not None:
                return any(r in values for r in refs)
            return any(p.match(r) for r in refs for p in patterns)

        if not patterns and values is None:
            return False
        stored = m.get("expandedRefs", [])
        if pg_doc is None:
            # MongoDB found it through stored segments: none of them has text on Postgres
            return hit(stored) and all(_chunks_of(r) == () for r in stored if hit([r]))
        return not hit(stored) and hit(pg_doc.get("expandedRefs", []))

    def _ref_link(self, m, p):
        out = dict(p)
        same_target = m.get("ref") == p.get("ref")
        if not same_target and isinstance(m.get("ref"), str) and isinstance(p.get("ref"), str):
            mc, pc = _chunks_of(m["ref"]), _chunks_of(p["ref"])
            if mc is not None and mc == pc:
                out["ref"] = m["ref"]
                same_target = True
                self.counts["ref_topic_link_ref_written_form"] += 1
        if same_target and m.get("expandedRefs") != p.get("expandedRefs"):
            out["expandedRefs"] = m.get("expandedRefs")
            self.counts["ref_topic_link_expanded_refs_not_stored"] += 1
        mo, po = m.get("order"), out.get("order")
        if (
            isinstance(mo, dict)
            and isinstance(po, dict)
            and mo.get("curatedPrimacy") == {}
            and "curatedPrimacy" not in po
        ):
            out["order"] = {**po, "curatedPrimacy": {}}
            self.counts["ref_topic_link_empty_curated_primacy"] += 1
        mc, pc = m.get("charLevelData"), p.get("charLevelData")
        if isinstance(mc, dict) and isinstance(pc, dict) and mc != pc:
            fixed = dict(pc)
            if "versionTitle" in mc and "versionTitle" not in pc:
                fixed["versionTitle"], fixed["language"] = mc["versionTitle"], mc.get("language")
                self.counts["char_level_edition_not_found"] += 1
            if mc.get("text") != fixed.get("text") and _plain(mc.get("text")) == _plain(fixed.get("text")):
                fixed["text"] = mc["text"]
                self.counts["char_level_text_plain_form"] += 1
            if (mc.get("startChar"), mc.get("endChar")) != (fixed.get("startChar"), fixed.get("endChar")):
                if self._same_span(m, mc, fixed):
                    fixed["startChar"], fixed["endChar"] = mc["startChar"], mc["endChar"]
                    self.counts["char_offsets_equivalent"] += 1
            out["charLevelData"] = fixed
        return out

    @staticmethod
    def _same_span(m, mc, pc) -> bool:
        """Both offset pairs mark the same plain text of the segment's string as Postgres renders it (byte-identical
        to MongoDB's for these links: the snapshot's text is checked by the other fields)."""
        from text_model.repository.topics import TopicLinkReader

        reader = TopicLinkReader()
        rows = reader.fetch(
            "SELECT rt.chunk_id, rt.edition_id, c.work_id FROM ref_topic_link l JOIN resource_target rt "
            "USING (external_resource_id) JOIN chunk c ON c.chunk_id = rt.chunk_id WHERE l.public_id = %s",
            (str(m["_id"]),),
        )
        if not rows or rows[0][1] is None:
            return False
        entry = reader._strings({tuple(rows[0])}).get(tuple(rows[0][:2]))
        if entry is None:
            return False
        html = entry[0]
        try:
            a = html[mc["startChar"] : mc["endChar"]]
            b = html[pc["startChar"] : pc["endChar"]]
        except TypeError:
            return False
        return _plain(a) == _plain(b)


# resources and lexicon -------------------------------------------------------------------------------------------

_KEYS = {
    "manuscripts": lambda d: d.get("slug"),
    "manuscript_pages": lambda d: (d.get("manuscript_slug"), str(d.get("page_id"))),
    "media": lambda d: (d.get("media_url"), d.get("description")),
    "guide": lambda d: json.dumps(d.get("questions"), sort_keys=True),
    "websites": lambda d: d.get("name"),
    "webpages": lambda d: d.get("url"),
    "passage": lambda d: (d.get("type"), d.get("source"), _chunks_of(d["full_ref"]) if d.get("full_ref") else None),
    "lexicon": lambda d: d.get("name"),
}
_REF_FIELDS = {"manuscript_pages": "contained_refs", "guide": "ref", "passage": "full_ref", "webpages": "refs"}
_EXPANDED_FIELDS = {
    "manuscript_pages": "expanded_refs",
    "guide": "expanded_refs",
    "passage": "ref_list",
    "webpages": "expandedRefs",
}


@lru_cache(maxsize=1)
def _entry_ids() -> dict:
    """{(lexicon, Mongo id): lexicon_entry_id} from the loader's id map."""
    out = {}
    for key, i in _pg_fetch("SELECT key, id FROM text_model_migration.id_map WHERE entity = 'lexicon_entry'"):
        name, _, oid = key.rpartition("|")
        out[oid] = i
    return out


class MongoResourceForms(MongoTopicForms):
    def documents(self, name, query, docs):
        from sefaria.system.database import db

        mongo_docs = list(getattr(db, name).find(dict(query)))
        if name == "lexicon_entry":
            return self._entries(mongo_docs, docs)
        key = _KEYS[name]
        pool = {}
        for d in docs:
            pool.setdefault(json.dumps(key(d), default=str), []).append(d)
        out, order = [], []
        for m in mongo_docs:
            k = json.dumps(key(self._normal_key_doc(name, m)), default=str)
            hits = pool.get(k)
            if hits:
                p = hits.pop(0)
                order.append(id(p))
                out.append(self._resource(name, m, p))
            elif name == "webpages" and not _pg_fetch(
                "SELECT 1 FROM webpage WHERE md5(url) = md5(%s)", (m.get("url"),)
            ):
                out.append(m)
                self.counts["webpage_not_in_loaded_sample"] += 1
        if order != [id(d) for d in docs if id(d) in set(order)]:
            self.counts["resource_set_order"] += 1
        for rest in pool.values():
            out.extend(rest)  # not explained: they stay, and the case fails
        return out

    @staticmethod
    def _normal_key_doc(name, m):
        if name == "passage" and m.get("full_ref"):
            return m
        return m

    def _resource(self, name, m, p):
        out = dict(p)
        out["_id"] = m["_id"]
        ref_field, exp_field = _REF_FIELDS.get(name), _EXPANDED_FIELDS.get(name)
        if name == "media":
            mr, pr = m.get("ref", []), p.get("ref", [])
            if len(mr) == len(pr):
                fixed = []
                for a, b in zip(mr, pr):
                    b = dict(b)
                    if a.get("sefaria_ref") != b.get("sefaria_ref") and _same_chunks(
                        a.get("sefaria_ref"), b.get("sefaria_ref")
                    ):
                        b["sefaria_ref"] = a["sefaria_ref"]
                        self.counts["resource_ref_written_form"] += 1
                    fixed.append(b)
                out["ref"] = fixed
            return out
        same = True
        if ref_field:
            mv, pv = m.get(ref_field), p.get(ref_field)
            if isinstance(mv, list) and isinstance(pv, list) and len(mv) == len(pv):
                fixed = []
                for a, b in zip(mv, pv):
                    if a != b and _same_chunks(a, b):
                        fixed.append(a)
                        self.counts["resource_ref_written_form"] += 1
                    else:
                        same = same and a == b
                        fixed.append(b)
                out[ref_field] = fixed
            elif isinstance(mv, str) and mv != pv:
                if _same_chunks(mv, pv):
                    out[ref_field] = mv
                    self.counts["resource_ref_written_form"] += 1
                else:
                    same = False
        if exp_field and same and m.get(exp_field) != p.get(exp_field):
            out[exp_field] = m.get(exp_field)
            self.counts["resource_expanded_refs_not_stored"] += 1
        return out

    def _entries(self, mongo_docs, docs):
        ids = _entry_ids()
        by_id = {d["_id"]: d for d in docs}
        out, order = [], []
        for m in mongo_docs:
            p = by_id.pop(ids.get(str(m["_id"])), None)
            if p is None:
                continue
            order.append(p["_id"])
            fixed = dict(p)
            fixed["_id"] = m["_id"]
            if "rid" in m and "rid" not in p:
                fixed["rid"] = m["rid"]
                self.counts["lexicon_entry_rid_not_stored"] += 1
            for k in ("prev_hw", "next_hw"):
                if m.get(k) != p.get(k):
                    if k in m:
                        fixed[k] = m[k]
                    else:
                        fixed.pop(k, None)
                    self.counts["lexicon_entry_chain_from_position"] += 1
            out.append(fixed)
        if order != [d["_id"] for d in docs if d["_id"] in set(order)]:
            self.counts["resource_set_order"] += 1
        out.extend(by_id.values())  # not explained: they stay
        return out


def _same_chunks(a, b) -> bool:
    if not (isinstance(a, str) and isinstance(b, str)):
        return False
    ca, cb = _chunks_of(a), _chunks_of(b)
    return ca is not None and ca == cb


@contextlib.contextmanager
def mongo_forms():
    from text_model.repository import lexicon, resources, topics

    forms = MongoTopicForms()
    resource_forms = MongoResourceForms()
    resource_forms.counts = forms.counts
    topics.MONGO_FORMS.append(forms)
    resources.MONGO_FORMS.append(resource_forms)
    lexicon.MONGO_FORMS.append(resource_forms)
    LAST_COUNTS.append(forms.counts)
    # the topic table of contents is built once per process from the link order: rebuilt under the oracle and again
    # after it (`topic_toc_link_order`)
    _drop_topic_toc()
    try:
        yield forms
    finally:
        topics.MONGO_FORMS.pop()
        resources.MONGO_FORMS.pop()
        lexicon.MONGO_FORMS.pop()
        _drop_topic_toc()


# the topic table of contents and the autocompleter are built once per process from topic and link order
TOPIC_TOC_KEYS = ("topic_toc", "topic_toc_json", "topic_toc_category_mapping", "full_auto_completer")


def _drop_topic_toc():
    """Drop what is built once per process from topic, link and entry order: the topic table of contents, the
    autocompleter, and the entries a dictionary node caches (`DictionaryNode.all_children`, entries in Mongo id order:
    `lexicon_entry_set_order`)."""
    import gc

    from sefaria.model.schema import DictionaryNode
    from sefaria.system.cache import gen_cache

    for key in TOPIC_TOC_KEYS:
        if gen_cache.is_registered(key):
            gen_cache.invalidate_local(key)
    for obj in gc.get_objects():
        # by type, not isinstance: isinstance reads `__class__`, which evaluates every lazy proxy alive in the process
        # (Django's SimpleLazyObject: a database read outside the test's unblock; any other lazy read as well)
        if issubclass(type(obj), DictionaryNode):
            obj._all_children_cache = None


def last_counts() -> dict:
    return dict(LAST_COUNTS[-1]) if LAST_COUNTS else {}


__all__ = ["RULES", "mongo_forms", "last_counts"]
