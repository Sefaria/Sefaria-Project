"""
The links oracle of the parity suites (sefaria/tests/parity/oracles.py, `links_decided_differences`): a failing case is
recomputed on Postgres with the decided differences of the links domain switched back to MongoDB's values, one link
and one field at a time, each only where the Postgres value is exactly what the decision makes of the MongoDB value.
If that reproduces the snapshot, the difference is explained, and the per-rule counts are logged with the case.

Test-only and read-only: it pushes an object onto `text_model.repository.links.MONGO_FORMS` (empty in the
application), reads MongoDB with the query the call site would have sent there, and maps Postgres links to MongoDB
documents through the loader's `text_model_migration.link_source` (link id -> Mongo `_id`) and problem log.

The rules (names as logged; reasons in RULES):
"""

from __future__ import annotations

import contextlib
from collections import Counter
from functools import lru_cache

from bson import ObjectId

RULES = {
    "links_dropped_by_ruling": "Owner ruling (load_links.md): the 115,098 links with an end that resolves to no chunk or "
    "anchor (a segment, range or node without text, an unparseable or sheet ref) were not loaded, and of 325 pairs "
    "of links with the same two targets one was kept. Accepted only for exactly those links, as the loader's problem "
    "log names them (`link_end_unresolved`, `link_bad_document`, `duplicate_link_dropped`).",
    "links_expanded_refs_gap": "complete-model.md section 5: a link is found through what its end points at (the stated "
    "range), not through MongoDB's stored `expandedRefs`. A link Postgres returns and MongoDB does not is accepted "
    "only when its stored `expandedRefs` miss the queried segments that its stated ref covers "
    "(reports/links_expanded_refs.md).",
    "links_expanded_refs_textless": "The same, the other way: MongoDB returns a loaded link through stored `expandedRefs` "
    "segments that have no text (no chunk; the text was shortened after the link was saved). Accepted only when every "
    "stored segment that matches the query resolves to no placement on Postgres.",
    "link_set_order": "LinkSet has no sort: MongoDB's natural order of the query is not data. The same links, in "
    "another order.",
    "link_id_served_as_id": "complete-model.md section 5 'Link ids' (decided): the integer link id is served as `_id`.",
    "link_ref_written_form": "An end's ref is built from its chunk or anchor (complete-model.md 4.1: ranges are clamped "
    "to text; a whole-daf or whole-section range is written as the range of its first and last segment with text). "
    "Accepted only when MongoDB's ref string resolves on Postgres to exactly the segments of the end.",
    "link_expanded_refs_not_stored": "`expandedRefs0/1` are not migrated (complete-model.md section 5): computed from "
    "the end's chunks. Accepted only on an end whose ref was accepted (same target).",
    "link_available_langs_computed": "`availableLangs` is not migrated (complete-model.md section 5): computed from the "
    "editions with text at the end's chunks; MongoDB's value was stored when the link was last saved (and its order "
    "depends on the history of edits).",
    "link_type_merged": "Decided 43: the 27 spellings of `type` became 20 values plus none (served as '').",
    "link_field_forms": "Stored forms the schema keeps in one form (Ruling 6 kind): `auto` as a boolean (94,388 strings "
    "and integers coerced), absent `generated_by`/`inline_reference`/`score` vs null, `inline_citation` false vs "
    "absent, an integral score stored as a float.",
    "link_fields_not_migrated": "complete-model.md section 5 'Not migrated': `anchorText`, `highlightedWords`, "
    "`is_first_comment`, `first_comment_indexes`, `first_comment_section_ref`.",
    "source_text_oid_edition": "`source_text_oid` is LINK.found_in_edition_id (an edition, not a version): served as "
    "the version of that edition in one of the link's works. Accepted when MongoDB's id names a version of the same "
    "edition, or the loader recovered or could not find the edition (problem log `source_edition_recovered`, "
    "`source_edition_not_found`).",
    "char_level_edition_not_found": "Loader data loss (load_links.md, problem `char_level_edition_not_found`, 9,804 "
    "links): the charLevelData version title names no migrated version, so the detail row has no edition and "
    "`versionTitle`/`language` cannot be served.",
    "first_comment_flags_computed": "complete-model.md section 5: `is_first_comment` (61 MongoDB links set by "
    "scripts/run_base_text_links.py) is not migrated; the table of contents computes the first comment with that "
    "script's own rule (`LinkSet.get_first_ref_in_linkset`). The stored flags are a snapshot of an old run: for "
    "Chizkuni/Deuteronomy and Ein Ayah/Shabbat MongoDB's own code gives today what Postgres gives (checked by "
    "running it on MongoDB). The flags exist for some pairs only (the others fall back to the first section with "
    "text); Postgres computes every pair of a commentary on several base texts.",
    "essay_version_language_not_stored": "Loader data loss: LINK_END_DETAIL keeps the essay edition selector (ALL / "
    "NONE) but not the `language` stored next to it ('en' or 'ALL'); served as 'en'.",
}
__doc__ += "\n".join(f"\n* `{k}`: {v}" for k, v in RULES.items())

_ABSENT = object()
NOT_MIGRATED = (
    "anchorText",
    "highlightedWords",
    "is_first_comment",
    "first_comment_indexes",
    "first_comment_section_ref",
)
LAST_COUNTS: list = []  # the counts of the last oracle run (read by oracles.explain_and_log)


def _pg_connection():
    from text_model.repository.library_docs import _connection

    return _connection()


def _fetch(sql, params=()):
    with _pg_connection().cursor() as cur:
        cur.execute(sql, params)
        return cur.fetchall()


@lru_cache(maxsize=1)
def _problems() -> dict[str, dict[str, str]]:
    """{mongo id: {problem code: detail}} of the links load."""
    out: dict[str, dict[str, str]] = {}
    for key, code, detail in _fetch(
        "SELECT key, code, detail FROM text_model_migration.problem WHERE domain = 'links' AND key IS NOT NULL"
    ):
        out.setdefault(key, {})[code] = detail
    return out


DROPPED_CODES = ("link_end_unresolved", "link_bad_document", "duplicate_link_dropped")
# Offsets the loader could not convert are marked on LINK_END_DETAIL and served as MongoDB stored them (Decided 57):
# they must agree exactly; the former rule `char_offsets_not_converted_at_load` is gone.


def _has(mongo_id, codes) -> bool:
    return any(c in _problems().get(mongo_id, {}) for c in codes)


def _mongo_ids(link_ids) -> dict[int, str]:
    if not link_ids:
        return {}
    return dict(
        _fetch(
            "SELECT link_id, mongo_id FROM text_model_migration.link_source WHERE link_id = ANY(%s)", (list(link_ids),)
        )
    )


def _link_ids(mongo_ids) -> dict[str, int]:
    if not mongo_ids:
        return {}
    return {
        m: lid
        for lid, m in _fetch(
            "SELECT link_id, mongo_id FROM text_model_migration.link_source WHERE mongo_id = ANY(%s)",
            (list(mongo_ids),),
        )
    }


@lru_cache(maxsize=4096)
def _edition_of_version(public_id: str):
    rows = _fetch("SELECT edition_id FROM edition_work WHERE public_id = %s", (public_id,))
    return rows[0][0] if rows else None


@lru_cache(maxsize=20000)
def _segments_of(tref: str):
    """The segment refs Postgres has text for in `tref` (its chunks, formatted), or None when it does not resolve."""
    from sefaria.model import Ref
    from text_model.repository.addresses import AddressResolver

    try:
        oref = Ref(tref)
    except Exception:  # noqa: BLE001 -- an unparseable ref names nothing
        return None
    resolver = AddressResolver(_pg_connection())
    addr = resolver.resolve(oref)
    if not addr.ok:
        return None
    names = resolver.chunk_refs(addr.chunk_ids)
    return tuple(names[c] for c in addr.chunk_ids)


class _Regexes:
    """The `$regex` clauses of a MongoDB link query on `expandedRefs0/1` (LinkSet(ref))."""

    def __init__(self, query):
        import re

        self.patterns = []
        for clause in (query or {}).get("$or", []):
            for field, cond in clause.items():
                if field.startswith("expandedRefs") and isinstance(cond, dict) and "$regex" in cond:
                    self.patterns.append(re.compile(cond["$regex"]))

    def match(self, tref) -> bool:
        return any(p.match(tref) for p in self.patterns)


class MongoLinkForms:
    """Pushed onto MONGO_FORMS while the oracle runs; `counts` holds how many values each rule accepted."""

    def __init__(self):
        self.counts = Counter()

    # ---- the set of links -------------------------------------------------------------------------------------

    def documents(self, query, docs, reconcile_only=False):
        """`docs` as MongoDB serves `query`. With `reconcile_only` (a call site that selects one link itself), only the
        fields of the links Postgres returned are reconciled."""
        from sefaria.system.database import db

        if query is None or not isinstance(query, dict):
            return docs
        if reconcile_only:
            pg_mongo = _mongo_ids([d["_id"] for d in docs if isinstance(d.get("_id"), int)])
            out = []
            for d in docs:
                mid = pg_mongo.get(d.get("_id"))
                m = db.links.find_one({"_id": ObjectId(mid)}) if mid else None
                out.append(self.reconcile(m, d) if m else d)
            return out
        mongo_docs = list(db.links.find(dict(query)))
        regexes = _Regexes(query)
        pg_mongo = _mongo_ids([d["_id"] for d in docs if isinstance(d.get("_id"), int)])
        by_mongo = {pg_mongo.get(d["_id"]): d for d in docs if pg_mongo.get(d["_id"])}
        loaded = _link_ids([str(m["_id"]) for m in mongo_docs if str(m["_id"]) not in by_mongo])
        out = []
        returned = set()
        for m in mongo_docs:
            mid = str(m["_id"])
            p = by_mongo.get(mid)
            if p is not None:
                out.append(self.reconcile(m, p))
                returned.add(mid)
            elif _has(mid, DROPPED_CODES):
                out.append(m)
                self.counts["links_dropped_by_ruling"] += 1
            elif mid in loaded and self._textless_match(m, regexes):
                out.append(m)
                self.counts["links_expanded_refs_textless"] += 1
        for d in docs:
            mid = pg_mongo.get(d.get("_id"))
            if mid in returned:
                continue
            if mid is not None and self._gap(mid, d, regexes):
                self.counts["links_expanded_refs_gap"] += 1
                continue
            out.append(d)  # not explained: stays, and the case fails
        pg_order = [pg_mongo.get(d.get("_id")) for d in docs]
        mongo_order = [str(m["_id"]) for m in mongo_docs]
        both = set(pg_order) & set(mongo_order)
        if [x for x in pg_order if x in both] != [x for x in mongo_order if x in both]:
            self.counts["link_set_order"] += 1
        return out

    def first_comment(self, commentary: str, base: str, computed):
        """The first comment section MongoDB's stored `is_first_comment` link holds for the pair, if any."""
        from sefaria.system.database import db

        doc = db.links.find_one(
            {"is_first_comment": True, "first_comment_indexes": {"$all": [commentary, base]}},
            {"first_comment_section_ref": 1},
        )
        if doc is None:
            # no flag for the pair: MongoDB falls back to the first section with text
            if computed is not None:
                self.counts["first_comment_flags_computed"] += 1
            return None
        if doc.get("first_comment_section_ref") != computed:
            self.counts["first_comment_flags_computed"] += 1
        return doc.get("first_comment_section_ref")

    def pair_link_ids(self, ids: dict) -> dict:
        """`get_link_counts`: per pair of titles, the links MongoDB counts (`$and` of `^<title> \\d` on `refs`), when
        the links Postgres counts are those minus links dropped by ruling."""
        from sefaria.system.database import db

        out = {}
        for (a, b), found in ids.items():
            query = {"$and": [{"refs": {"$regex": rf"^{a} \d"}}, {"refs": {"$regex": rf"^{b} \d"}}]}
            mongo = {str(d["_id"]) for d in db.links.find(query, {"_id": 1})}
            pg = set(_mongo_ids(found).values())
            missing = mongo - pg
            if pg <= mongo and all(_has(m, DROPPED_CODES) for m in missing):
                self.counts["links_dropped_by_ruling"] += len(missing)
                out[(a, b)] = mongo
            else:
                out[(a, b)] = found
        return out

    def _textless_match(self, m, regexes) -> bool:
        hits = [t for i in (0, 1) for t in m.get(f"expandedRefs{i}", []) if regexes.match(t)]
        return bool(hits) and all(_segments_of(t) == () for t in hits)

    def _gap(self, mongo_id, pg_doc, regexes) -> bool:
        from sefaria.system.database import db

        m = db.links.find_one({"_id": ObjectId(mongo_id)})
        if m is None or not regexes.patterns:
            return False
        stored = [t for i in (0, 1) for t in m.get(f"expandedRefs{i}", [])]
        served = [t for i in (0, 1) for t in pg_doc.get(f"expandedRefs{i}", [])]
        return not any(regexes.match(t) for t in stored) and any(regexes.match(t) for t in served)

    # ---- one link ---------------------------------------------------------------------------------------------

    def reconcile(self, m: dict, p: dict) -> dict:
        from text_model.migration.links import coerce_auto, merge_link_type

        mid = str(m["_id"])
        out = dict(p)
        out["_id"] = m["_id"]
        self.counts["link_id_served_as_id"] += 1
        same_target = [False, False]
        refs = list(p.get("refs", []))
        for i in (0, 1):
            mr, pr = m["refs"][i], refs[i] if i < len(refs) else None
            if mr == pr:
                same_target[i] = True
            elif (
                pr is not None and _segments_of(mr) is not None and list(_segments_of(mr)) == p.get(f"expandedRefs{i}")
            ):
                refs[i] = mr
                same_target[i] = True
                self.counts["link_ref_written_form"] += 1
        out["refs"] = refs
        for i in (0, 1):
            key = f"expandedRefs{i}"
            if same_target[i] and key in m and m[key] != p.get(key):
                out[key] = m[key]
                self.counts["link_expanded_refs_not_stored"] += 1
        if m.get("availableLangs", _ABSENT) != p.get("availableLangs", _ABSENT):
            if "availableLangs" in m:
                out["availableLangs"] = m["availableLangs"]
            else:  # 39,309 MongoDB links have none
                out.pop("availableLangs", None)
            self.counts["link_available_langs_computed"] += 1
        if m.get("type") != p.get("type") and (merge_link_type(m.get("type"))[0] or "") == p.get("type"):
            out["type"] = m.get("type")
            self.counts["link_type_merged"] += 1
        self._forms(m, p, out, coerce_auto)
        for key in NOT_MIGRATED:
            if key in m and key not in p:
                out[key] = m[key]
                self.counts["link_fields_not_migrated"] += 1
        self._source_text_oid(mid, m, p, out)
        self._char_level(mid, m, p, out)
        self._essay(m, p, out)
        return out

    def _forms(self, m, p, out, coerce_auto):
        if m.get("auto") != p.get("auto") and coerce_auto(m.get("auto"))[0] == p.get("auto"):
            if "auto" in m:
                out["auto"] = m["auto"]
            else:
                out.pop("auto", None)
            self.counts["link_field_forms"] += 1
        for key in ("generated_by", "inline_reference", "score"):
            if key not in m and key in p and p[key] is None:
                del out[key]
                self.counts["link_field_forms"] += 1
            elif key in m and m[key] is None and key not in p:
                out[key] = None
                self.counts["link_field_forms"] += 1
        if "score" in m and "score" in p and m["score"] != p["score"] and float(m["score"]) == float(p["score"]):
            out["score"] = m["score"]
            self.counts["link_field_forms"] += 1
        if m.get("inline_citation") is False and "inline_citation" not in p:
            out["inline_citation"] = False
            self.counts["link_field_forms"] += 1

    def _source_text_oid(self, mid, m, p, out):
        mo, po = m.get("source_text_oid"), p.get("source_text_oid")
        if mo == po or (mo is None and po is None):
            if "source_text_oid" not in m and "source_text_oid" in out and po is None:
                del out["source_text_oid"]
                self.counts["link_field_forms"] += 1
            return
        ms, ps = str(mo).lower() if mo else None, str(po) if po else None
        ok = False
        if (
            ms
            and ps
            and _edition_of_version(ms) is not None
            and _edition_of_version(ms) == _edition_of_version(ps)
            or ms
            and _has(mid, ("source_edition_recovered",))
            or ms
            and ps is None
            and _has(mid, ("source_edition_not_found",))
        ):
            ok = True
        if ok:
            out["source_text_oid"] = mo
            self.counts["source_text_oid_edition"] += 1

    def _char_level(self, mid, m, p, out):
        mc, pc = m.get("charLevelData"), p.get("charLevelData")
        if mc == pc or not isinstance(mc, list) or not isinstance(pc, list) or len(mc) != 2 or len(pc) != 2:
            return
        fixed = []
        for i in (0, 1):
            a, b = dict(mc[i]), dict(pc[i])
            if a == b:
                fixed.append(a)
                continue
            if _has(mid, ("char_level_edition_not_found",)) and "versionTitle" not in b:
                b["versionTitle"], b["language"] = a.get("versionTitle"), a.get("language")
                self.counts["char_level_edition_not_found"] += 1
            fixed.append(b if a != b else a)
        out["charLevelData"] = fixed

    def _essay(self, m, p, out):
        mv, pv = m.get("versions"), p.get("versions")
        if not (isinstance(mv, list) and isinstance(pv, list)) or mv == pv or len(mv) != len(pv):
            return
        fixed = []
        for a, b in zip(mv, pv):
            if (
                a != b
                and a.get("title") == b.get("title")
                and a.get("title") in ("ALL", "NONE")
                and b.get("language") == "en"
            ):
                fixed.append(a)
                self.counts["essay_version_language_not_stored"] += 1
            else:
                fixed.append(b)
        out["versions"] = fixed


@contextlib.contextmanager
def mongo_forms():
    from text_model.repository import links

    forms = MongoLinkForms()
    links.MONGO_FORMS.append(forms)
    LAST_COUNTS.append(forms.counts)
    try:
        yield forms
    finally:
        links.MONGO_FORMS.pop()


def last_counts() -> dict:
    return dict(LAST_COUNTS[-1]) if LAST_COUNTS else {}


__all__ = ["RULES", "mongo_forms", "last_counts"]
