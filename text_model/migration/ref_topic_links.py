"""Domain `ref_topic_links`: topics tagged on text and on sheets, and the topic items that need refs resolved
(complete-model.md 6.2). Needs `works`, `structures`, `texts`, `refnodes` and `topics` loaded.

Units (each its own transaction and checkpoint, resumable):
  `parasha_anchors`   django_topics_topic.parasha_anchor_id for the 71 parasha topics (Mongo `ref.en` -> anchor)
  `work_author`       work_author rows from `index.authors` (topic slugs), position = list order
  `links:<last _id>`  batches of `topic_links` with class refTopic: EXTERNAL_RESOURCE (kind ref_topic_link) +
                      REF_TOPIC_LINK + RESOURCE_TARGET (+ REF_TOPIC_LINK_DESCRIPTION rows)
  `topic_stat`        TOPIC_STAT recounted from the loaded links (Topic.recount_sources: mentions excluded)

Per link: `public_id` = Mongo `_id`; `toTopic` / `unambiguousToTopic` through the topics' slug map with the `_old_slug`
fallback (a `toTopic` that is no topic, even through an old slug, cannot be stored: `topic_id` is NOT NULL, so such a
link is not migrated and is flagged `ref_topic_link_topic_missing`); `order` is split into `curated_rank_en/he`
(`curatedPrimacy`), `editorial_position` (`custom_order`), `user_votes` and `ranking_scores` (everything else);
the target is a chunk, an anchor, `sheet_id` or `unresolved_ref`.

`charLevelData` (version title, language, offsets into the segment string INCLUDING HTML tags, matched text) goes to the
target's `edition_id`, `start_offset`, `end_offset` and `matched_text`; the offsets are converted to offsets into
`STRING.plain_text` with `offsets.convert_offsets` (Decided item 46). A link whose raw slice no longer equals the stored
text is stale: still converted (when the offset exists in the current string), flagged
`ref_topic_link_offsets_stale`.
"""

from __future__ import annotations

import time

from text_model.migration.base import SIDE_SCHEMA, Context, Json
from text_model.migration.dh_candidates import dh_rules, source_html
from text_model.migration.offsets import convert_offsets, strip_tags_plain
from text_model.migration.resource_lib import (
    TARGET_COLUMNS,
    Flagger,
    TargetResolver,
    clean_text,
    count,
    detail_totals_report,
    reason_code,
    sheet_too_large,
    stream_units,
    target_row,
    title_prefix_query,
)
from text_model.migration.resources import _bool, _str, delete_resources
from text_model.migration.topics import TopicIdMap

DESCRIPTION = "ref-topic links (with targets and descriptions), parasha anchors, work authors, topic stats"

LINK_FIELDS = {
    "toTopic", "linkType", "class", "dataSource", "ref", "expandedRefs", "is_sheet", "order", "charLevelData",
    "generatedBy", "unambiguousToTopic", "descriptions", "isJudgementCall",
}  # fmt: skip
CHAR_FIELDS = {"startChar", "endChar", "versionTitle", "language", "text"}
DESCRIPTION_FIELDS = {"title", "prompt", "ai_title", "ai_prompt", "ai_context", "published", "review_state"}
ORDER_EDITORIAL = {"curatedPrimacy", "custom_order", "user_votes"}
REVIEW_STATES = {"reviewed", "edited", "not reviewed"}
LINK_COLUMNS = [
    "external_resource_id", "public_id", "generated_by", "is_judgement_call", "curated_rank_en", "curated_rank_he",
    "editorial_position", "user_votes", "ranking_scores", "topic_id", "topic_data_source_id", "topic_link_type_id",
    "unambiguous_topic_id", "original_start_char", "original_end_char",
]  # fmt: skip
DESCRIPTION_COLUMNS = [
    "external_resource_id", "language", "title", "learning_prompt", "ai_draft_title", "ai_draft_learning_prompt",
    "ai_draft_context", "is_published", "review_state",
]  # fmt: skip


# --------------------------------------------------------------------------------------------------------------------
# Pure mappers
# --------------------------------------------------------------------------------------------------------------------


def split_order(order, P: Flagger, key: str) -> dict:
    """`order` -> the editorial columns and the `ranking_scores` rest. `user_votes` is an average for 6,030 links (3.5,
    4.33...): the column is numeric and holds them as they are."""
    out = {
        "curated_rank_en": None,
        "curated_rank_he": None,
        "editorial_position": None,
        "user_votes": None,
        "ranking_scores": None,
    }
    if order is None:
        return out
    if not isinstance(order, dict):
        P.unexpected_type("ref_topic_link", key, "order", order, "dict")
        return out
    rest = {k: v for k, v in order.items() if k not in ORDER_EDITORIAL}
    cp = order.get("curatedPrimacy")
    if cp is not None:
        if not isinstance(cp, dict):
            P.unexpected_type("ref_topic_link", key, "order.curatedPrimacy", cp, "dict")
            rest["curatedPrimacy"] = cp
        else:
            for lang, v in cp.items():
                col = {"en": "curated_rank_en", "he": "curated_rank_he"}.get(lang)
                if col is None or isinstance(v, bool) or not isinstance(v, int):
                    P("curated_primacy_unexpected", key, {"lang": lang, "value": repr(v)[:60]}, entity="ref_topic_link")
                    rest.setdefault("curatedPrimacy", {})[lang] = v
                else:
                    out[col] = v
    if "custom_order" in order:
        v = order["custom_order"]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            P.unexpected_type("ref_topic_link", key, "order.custom_order", v, "number")
            rest["custom_order"] = v
        else:
            out["editorial_position"] = v
    if "user_votes" in order:
        v = order["user_votes"]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            P.unexpected_type("ref_topic_link", key, "order.user_votes", v, "number")
            rest["user_votes"] = v
        else:
            # numeric column (owner ruling 2026-11-26): averages such as 3.5 or 4.33 are stored as they are
            out["user_votes"] = v
    out["ranking_scores"] = rest or None
    return out


def map_description(lang, d, P: Flagger, key: str):
    if not isinstance(d, dict):
        P.unexpected_type("ref_topic_link_description", key, f"descriptions.{lang}", d, "dict")
        return None
    for k in d:
        if k not in DESCRIPTION_FIELDS:
            P(
                "unknown_field",
                key,
                {"field": f"descriptions.{lang}.{k}", "value": repr(d[k])[:100]},
                entity="ref_topic_link_description",
            )
    if lang not in ("en", "he"):
        P(
            "description_language_unexpected",
            key,
            {"language": lang},
            entity="ref_topic_link_description",
            severity="warning",
        )
    state = d.get("review_state")
    if state is not None and state not in REVIEW_STATES:
        P("review_state_unexpected", key, {"value": repr(state)[:60]}, entity="ref_topic_link_description")
        state = None
    E = "ref_topic_link_description"
    return {
        "language": lang,
        "title": _str(P, E, key, "title", d.get("title")),
        "learning_prompt": _str(P, E, key, "prompt", d.get("prompt")),
        "ai_draft_title": _str(P, E, key, "ai_title", d.get("ai_title")),
        "ai_draft_learning_prompt": _str(P, E, key, "ai_prompt", d.get("ai_prompt")),
        "ai_draft_context": _str(P, E, key, "ai_context", d.get("ai_context")),
        "is_published": _bool(P, E, key, "published", d.get("published")),
        "review_state": state,
    }


class Lookups:
    """Slug -> id maps read from the database (topics loader's output) plus the version -> edition map."""

    def __init__(self, ctx: Context):
        self.topics = TopicIdMap()
        self.link_types: dict[str, int] = {}
        self.data_sources: dict[str, int] = {}
        self.editions: dict[tuple, int] = {}
        self.refresh(ctx)

    def refresh(self, ctx: Context):
        with ctx.conn.cursor() as cur:
            cur.execute("SELECT slug, topic_id FROM django_topics_topic")
            rows = cur.fetchall()
            self.topics.slug_to_id = dict(rows)
            id_to_slug = {i: s for s, i in rows}
            cur.execute("SELECT value, topic_id FROM topic_alt_id WHERE scheme = '_old_slug'")
            self.topics.old_slug_targets.clear()
            for old, tid in cur.fetchall():
                if tid in id_to_slug:
                    self.topics.add_old_slug(old, id_to_slug[tid])
            cur.execute("SELECT slug, topic_link_type_id FROM topic_link_type")
            self.link_types = dict(cur.fetchall())
            cur.execute("SELECT slug, topic_data_source_id FROM topic_data_source")
            self.data_sources = dict(cur.fetchall())
            # (work_id, versionTitle, language) -> edition_id, through the Mongo version ids kept as edition_work.public_id
            cur.execute("SELECT public_id, edition_id, work_id FROM edition_work")
            ew = {pid: (eid, wid) for pid, eid, wid in cur.fetchall()}
        self.editions = {}
        for v in ctx.mongo.texts.find({}, {"title": 1, "versionTitle": 1, "language": 1}):
            hit = ew.get(str(v["_id"]))
            if hit:
                self.editions[(hit[1], v.get("versionTitle"), v.get("language"))] = hit[0]

    def topic(self, slug):
        return self.topics.resolve(slug)


class StringSource:
    """The stored HTML, plain text and dibbur-hamatchil prefix length of (chunk, edition) pairs, per batch."""

    def __init__(self, ctx: Context):
        self.ctx = ctx

    def fetch(self, pairs: set) -> dict:
        from text_model.migration.roundtrip import load_parsed

        if not pairs:
            return {}
        chunks = sorted({c for c, _ in pairs})
        editions = sorted({e for _, e in pairs})
        out = {}
        with self.ctx.conn.cursor() as cur:
            cur.execute(
                "SELECT ce.chunk_id, ce.edition_id, ce.string_ids, c.work_id FROM chunk_edition ce "
                "JOIN chunk c USING (chunk_id) WHERE ce.chunk_id = ANY(%s) AND ce.edition_id = ANY(%s)",
                (chunks, editions),
            )
            rows = [r for r in cur.fetchall() if (r[0], r[1]) in pairs]
            rules = dh_rules(
                lambda sql, params: (cur.execute(sql, params), cur.fetchall())[1],
                "ew.edition_id = ANY(%s)",
                (editions,),
            )
        sids = [s for _, _, ids, _ in rows for s in ids]
        parsed = load_parsed(self.ctx, sids)
        for chunk, edition, ids, work in rows:
            if len(ids) != 1:
                out[(chunk, edition)] = ("multi_string", None, None, 0)
                continue
            p = parsed[ids[0]]
            # dash-form splits (owner ruling E): offsets count the Mongo source, not the bold rendering
            html, prefix = source_html(p, rules.get((edition, work)))
            out[(chunk, edition)] = ("ok", html, p.plain_text, prefix)
        return out


def convert_char_level(P: Flagger, key: str, cld, target, lookups: Lookups, strings: dict, pending: list):
    """First pass (before the strings are fetched): the edition of a charLevelData, or None. Returns a dict with the
    target extras so far; offsets are filled by `finish_char_level` once the strings are in."""
    if not isinstance(cld, dict):
        P.unexpected_type("ref_topic_link", key, "charLevelData", cld, "dict")
        return None
    for k in cld:
        if k not in CHAR_FIELDS:
            P("unknown_field", key, {"field": f"charLevelData.{k}"}, entity="ref_topic_link")
    work_id = target[-1] if target[0] in ("chunk", "anchor", "unresolved") else None
    vt, lang = cld.get("versionTitle"), cld.get("language")
    edition = lookups.editions.get((work_id, vt, lang)) if work_id is not None else None
    text = cld.get("text")
    extra = {
        "edition_id": edition,
        "matched_text": strip_tags_plain(text) if isinstance(text, str) else None,
        "start_offset": None,
        "end_offset": None,
        "_cld": cld,
    }
    if isinstance(text, str):
        extra["matched_text"] = clean_text(P, "ref_topic_link", key, "charLevelData.text", extra["matched_text"])
    if target[0] != "chunk":
        P(
            "charleveldata_on_non_segment_ref",
            key,
            {"target": target[0], "ref_work": work_id},
            entity="ref_topic_link",
            severity="warning",
        )
    if edition is None:
        P(
            "charleveldata_edition_not_found",
            key,
            {"versionTitle": vt, "language": lang, "work_id": work_id},
            entity="ref_topic_link",
            severity="warning",
        )
    elif target[0] == "chunk":
        pending.append((target[1], edition))
    return extra


def original_offsets(cld, extra) -> tuple:
    """(startChar, endChar) of a charLevelData whose offsets were not converted to plain-text offsets (owner ruling D,
    2026-11-26: kept so nothing is lost and they can be fixed later); (None, None) when converted or absent."""
    if not isinstance(cld, dict):
        return None, None
    if extra is not None and extra.get("start_offset") is not None:
        return None, None
    s, e = cld.get("startChar"), cld.get("endChar")
    ok = all(isinstance(x, int) and not isinstance(x, bool) and -(2**31) <= x < 2**31 for x in (s, e))
    return (s, e) if ok else (None, None)


def finish_char_level(P: Flagger, key: str, extra: dict, target, strings: dict, ctx):
    cld = extra.pop("_cld")
    s, e, text = cld.get("startChar"), cld.get("endChar"), cld.get("text")
    if target[0] != "chunk" or extra["edition_id"] is None:
        count(ctx, "offsets_not_converted_no_string")
        return
    entry = strings.get((target[1], extra["edition_id"]))
    if entry is None:
        P(
            "charleveldata_string_missing",
            key,
            {"chunk_id": target[1], "edition_id": extra["edition_id"]},
            entity="ref_topic_link",
            severity="warning",
        )
        count(ctx, "offsets_not_converted_no_string")
        return
    status, html, plain, prefix = entry
    if status != "ok":
        P("charleveldata_string_unusable", key, {"status": status}, entity="ref_topic_link")
        return
    res = convert_offsets(html, plain, prefix, s, e)
    raw_slice_matches = isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(html) and html[s:e] == text
    if res.status != "ok":
        P(
            f"ref_topic_link_offsets_{res.status}",
            key,
            {"startChar": s, "endChar": e, "text": text, "string_length": len(html)},
            entity="ref_topic_link",
            severity="warning",
        )
        count(ctx, f"offsets_{res.status}")
        return
    extra["start_offset"], extra["end_offset"] = res.plain_start, res.plain_end
    plain_slice = plain[res.plain_start : res.plain_end]
    if raw_slice_matches:
        count(ctx, "offsets_converted_fresh")
        if plain_slice != extra["matched_text"]:
            P(
                "matched_text_differs_from_plain_slice",
                key,
                {"text": text, "plain": plain_slice},
                entity="ref_topic_link",
                severity="info",
            )
            extra["matched_text"] = plain_slice
    else:
        count(ctx, "offsets_converted_stale")
        P(
            "ref_topic_link_offsets_stale",
            key,
            {
                "startChar": s,
                "endChar": e,
                "text": text,
                "now_at_offsets": html[s:e] if isinstance(s, int) and isinstance(e, int) else None,
            },
            entity="ref_topic_link",
            severity="warning",
        )


# --------------------------------------------------------------------------------------------------------------------
# Units
# --------------------------------------------------------------------------------------------------------------------


class State:
    def __init__(self, ctx: Context):
        self.P = Flagger(ctx)
        self.targets = TargetResolver(ctx)
        self.lookups: Lookups | None = None
        self.strings = StringSource(ctx)


def get_state(ctx: Context) -> State:
    st = ctx.options.extra.get("ref_topic_links_state")
    if st is None:
        st = State(ctx)
        ctx.options.extra["ref_topic_links_state"] = st
    return st


def lookups_for(ctx, st: State) -> Lookups:
    if st.lookups is None:
        st.lookups = Lookups(ctx)
    return st.lookups


def load_parasha_anchors(ctx: Context, unit, payload) -> int:
    """Topics with a `ref` ({en, he, url}) get `parasha_anchor_id`: the anchor of the parasha's range. The he and url
    forms are derived from the anchor (Ref.he_normal / Ref.url) and checked against what Mongo stores."""
    st = get_state(ctx)
    P = st.P
    lk = lookups_for(ctx, st)
    from sefaria.model import Ref

    rows = []
    docs = list(ctx.mongo.topics.find({"ref": {"$exists": True}}, {"slug": 1, "ref": 1, "parasha": 1}).sort("_id", 1))
    targets = {}
    for d in docs:
        slug = d["slug"]
        ref = d.get("ref")
        if not isinstance(ref, dict) or not isinstance(ref.get("en"), str):
            P.unexpected_type("topic", slug, "ref", ref, "dict with en")
            continue
        tid, how = lk.topic(slug)
        if tid is None:
            P("parasha_topic_missing", slug, None, entity="topic")
            continue
        t = st.targets.resolve(ref["en"])
        if t[0] == "chunk":
            # a one-segment parasha cannot happen today; it would need a range anchor over one chunk
            P("parasha_ref_is_single_segment", slug, {"ref": ref["en"]}, entity="topic")
            continue
        if t[0] != "anchor":
            P(
                f"parasha_ref_{reason_code(t[1]) if t[0] == 'unresolved' else t[0]}",
                slug,
                {"ref": ref["en"]},
                entity="topic",
            )
            continue
        targets[slug] = t
        rows.append((slug, tid, ref))
    anchor_ids = st.targets.ensure_anchors(targets.values())
    updates = []
    for slug, tid, ref in rows:
        updates.append((tid, anchor_ids[targets[slug][1]]))
        try:
            oref = Ref(ref["en"])
            if oref.he_normal() != ref.get("he") or oref.url() != ref.get("url"):
                P(
                    "parasha_ref_forms_differ",
                    slug,
                    {"stored": ref, "derived_he": oref.he_normal(), "derived_url": oref.url()},
                    entity="topic",
                    severity="info",
                )
        except Exception as exc:  # noqa: BLE001
            P("parasha_ref_forms_unchecked", slug, repr(exc)[:150], entity="topic", severity="info")
    with ctx.conn.cursor() as cur:
        cur.execute("UPDATE django_topics_topic SET parasha_anchor_id = NULL WHERE parasha_anchor_id IS NOT NULL")
    ctx.execute_values(
        "UPDATE django_topics_topic SET parasha_anchor_id = v.a FROM (VALUES %s) AS v(t, a) WHERE topic_id = v.t",
        updates,
        template="(%s::integer, %s::integer)",
    )
    count(ctx, "parasha_topics_in_mongo", len(docs))
    count(ctx, "parasha_anchors_set", len(updates))
    return len(updates)


def load_work_author(ctx: Context, unit, payload) -> int:
    st = get_state(ctx)
    P = st.P
    lk = lookups_for(ctx, st)
    rows, seen = [], set()
    n_authors = 0
    for d in ctx.mongo.index.find({"authors": {"$exists": True}}, {"title": 1, "authors": 1}):
        title = d["title"]
        authors = d.get("authors")
        if not isinstance(authors, list):
            P.unexpected_type("index", title, "authors", authors, "list")
            continue
        wid = ctx.ids.get("work", title)
        for pos, slug in enumerate(authors):
            n_authors += 1
            if wid is None:
                P("work_author_work_not_migrated", title, {"slug": slug}, entity="work_author", severity="warning")
                continue
            if not isinstance(slug, str):
                P.unexpected_type("work_author", title, "authors[]", slug, "str")
                continue
            tid, how = lk.topic(slug)
            if tid is None:
                P("work_author_topic_missing", title, {"slug": slug, "how": how}, entity="work_author")
                continue
            if how == "old_slug":
                P("work_author_topic_via_old_slug", title, {"slug": slug}, entity="work_author", severity="info")
            if (wid, tid) in seen:
                P("work_author_duplicate", title, {"slug": slug}, entity="work_author", severity="warning")
                continue
            seen.add((wid, tid))
            rows.append((wid, tid, pos))
    with ctx.conn.cursor() as cur:
        cur.execute("DELETE FROM work_author")
    ctx.copy("work_author", ["work_id", "topic_id", "position"], rows)
    count(ctx, "authors_in_mongo", n_authors)
    count(ctx, "work_author_rows", len(rows))
    return len(rows)


def delete_links(cur, ids: list[int]):
    if not ids:
        return
    cur.execute("DELETE FROM ref_topic_link_description WHERE external_resource_id = ANY(%s)", (ids,))
    delete_resources(cur, ids, "ref_topic_link")


def load_link_batch(ctx: Context, unit, docs) -> int:
    st = get_state(ctx)
    P = st.P
    lk = lookups_for(ctx, st)
    st.targets.anchors.begin_unit()
    E = "ref_topic_link"
    count(ctx, "documents", len(docs))
    items = []  # (doc key, row dict, ref, order split, descriptions, cld)
    for d in docs:
        key = str(d["_id"])
        P.check_fields(d, LINK_FIELDS, E, key)
        if d.get("class") != "refTopic":
            P("unexpected_link_class", key, {"class": repr(d.get("class"))}, entity=E)
            continue
        slug = d.get("toTopic")
        tid, how = lk.topic(slug) if isinstance(slug, str) else (None, "invalid")
        if tid is None:
            P(
                "ref_topic_link_topic_missing",
                key,
                {"toTopic": repr(slug)[:100], "how": how, "ref": d.get("ref")},
                entity=E,
            )
            count(ctx, "not_migrated_topic_missing")
            continue
        if how == "old_slug":
            P("ref_topic_link_topic_via_old_slug", key, {"toTopic": slug}, entity=E, severity="info")
        elif how == "ambiguous_old_slug":
            P("ref_topic_link_topic_ambiguous_old_slug", key, {"toTopic": slug}, entity=E)
        lt = d.get("linkType")
        ltid = lk.link_types.get(lt) if isinstance(lt, str) else None
        if ltid is None:
            P("ref_topic_link_unknown_link_type", key, {"linkType": repr(lt)[:60]}, entity=E)
            count(ctx, "not_migrated_link_type")
            continue
        ds = d.get("dataSource")
        dsid = lk.data_sources.get(ds) if isinstance(ds, str) else None
        if dsid is None:
            P("ref_topic_link_unknown_data_source", key, {"dataSource": repr(ds)[:60]}, entity=E, severity="warning")
        uslug = d.get("unambiguousToTopic")
        uid = None
        if uslug is not None:
            uid, uhow = lk.topic(uslug) if isinstance(uslug, str) else (None, "invalid")
            if uid is None:
                P(
                    "ref_topic_link_unambiguous_topic_missing",
                    key,
                    {"unambiguousToTopic": repr(uslug)[:100], "how": uhow},
                    entity=E,
                    severity="warning",
                )
            elif uhow == "old_slug":
                P(
                    "ref_topic_link_unambiguous_topic_via_old_slug",
                    key,
                    {"unambiguousToTopic": uslug},
                    entity=E,
                    severity="info",
                )
        ref = d.get("ref")
        if not isinstance(ref, str):
            P("ref_topic_link_ref_not_string", key, {"ref": repr(ref)[:100]}, entity=E)
            ref = str(ref)
        order = split_order(d.get("order"), P, key)
        row = {
            "public_id": key,
            "generated_by": _str(P, E, key, "generatedBy", d.get("generatedBy")),
            "is_judgement_call": _bool(P, E, key, "isJudgementCall", d.get("isJudgementCall")),
            "topic_id": tid,
            "topic_data_source_id": dsid,
            "topic_link_type_id": ltid,
            "unambiguous_topic_id": uid,
            **order,
        }
        items.append((key, row, ref, d.get("descriptions"), d.get("charLevelData"), d.get("is_sheet")))
    if not items:
        return 0
    targets = [st.targets.resolve(ref) for _, _, ref, _, _, _ in items]
    anchor_ids = st.targets.ensure_anchors(targets)
    # character-level data: editions first, then the strings of the batch
    extras, pending = {}, []
    for (key, _, _, _, cld, _), t in zip(items, targets):
        if cld is not None:
            ex = convert_char_level(P, key, cld, t, lk, {}, pending)
            if ex is not None:
                extras[key] = ex
    strings = st.strings.fetch(set(pending))
    for (key, _, _, _, _, _), t in zip(items, targets):
        if key in extras:
            finish_char_level(P, key, extras[key], t, strings, ctx)
    ids = ctx.ids.allocate("external_resource", len(items))
    public_ids = [k for k, *_ in items]
    with ctx.conn.cursor() as cur:  # replace on rerun
        cur.execute("SELECT external_resource_id FROM ref_topic_link WHERE public_id = ANY(%s)", (public_ids,))
        delete_links(cur, [r[0] for r in cur.fetchall()])
    ctx.copy("external_resource", ["external_resource_id", "kind"], [(i, "ref_topic_link") for i in ids])
    ctx.copy(
        "ref_topic_link",
        LINK_COLUMNS,
        [
            (
                rid,
                row["public_id"], row["generated_by"], row["is_judgement_call"], row["curated_rank_en"],
                row["curated_rank_he"], row["editorial_position"], row["user_votes"],
                None if row["ranking_scores"] is None else Json(row["ranking_scores"]),
                row["topic_id"], row["topic_data_source_id"], row["topic_link_type_id"], row["unambiguous_topic_id"],
                *original_offsets(cld, extras.get(key)),
            )
            for rid, (key, row, _, _, cld, _) in zip(ids, items)
        ],
    )  # fmt: skip
    rows, kinds = [], {"chunk": 0, "anchor": 0, "sheet": 0, "unresolved": 0}
    desc_rows = []
    for rid, (key, row, ref, descs, cld, is_sheet), t in zip(ids, items, targets):
        extra = {k: v for k, v in extras.get(key, {}).items() if not k.startswith("_")}
        if t[0] == "unresolved":
            kinds["unresolved"] += 1
            P(
                f"ref_topic_link_ref_{reason_code(t[1])}",
                key,
                {"ref": ref, "reason": t[1]},
                entity=E,
                severity="warning",
            )
        elif sheet_too_large(t):
            kinds["unresolved"] += 1
            P("ref_topic_link_sheet_id_out_of_range", key, {"ref": ref}, entity=E)
        else:
            kinds[t[0]] += 1
        if (t[0] == "sheet") != bool(is_sheet):
            P("is_sheet_mismatch", key, {"ref": ref, "is_sheet": is_sheet, "target": t[0]}, entity=E, severity="info")
        rows.append(target_row(rid, "ref_topic_link", 0, t, anchor_ids, ref, **extra))
        if descs is not None:
            if not isinstance(descs, dict):
                P.unexpected_type(E, key, "descriptions", descs, "dict")
            else:
                for lang, dd in descs.items():
                    m = map_description(lang, dd, P, key)
                    if m is not None:
                        desc_rows.append((rid, *[m[c] for c in DESCRIPTION_COLUMNS[1:]]))
    ctx.copy("resource_target", TARGET_COLUMNS, rows)
    ctx.copy("ref_topic_link_description", DESCRIPTION_COLUMNS, desc_rows)
    for k, n in kinds.items():
        count(ctx, f"targets_{k}", n)
    count(ctx, "links_inserted", len(ids))
    count(ctx, "descriptions", len(desc_rows))
    count(ctx, "with_char_level_data", len(extras))
    with ctx.conn.cursor() as cur:
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cur.execute("SET CONSTRAINTS ALL DEFERRED")
    return len(ids)


# The derivation of TOPIC_STAT (`Topic.recount_sources`: mentions excluded), shared with the write path
# (text_model/repository/write_topics.py). `{where}` restricts the topics ("" for all).
TOPIC_STAT_SELECT = """
SELECT t.topic_id,
       count(*) FILTER (WHERE rtl.external_resource_id IS NOT NULL AND rt.sheet_id IS NULL),
       count(*) FILTER (WHERE rt.sheet_id IS NOT NULL)
FROM django_topics_topic t
LEFT JOIN (ref_topic_link rtl JOIN topic_link_type lt USING (topic_link_type_id)
           JOIN resource_target rt USING (external_resource_id)) ON rtl.topic_id = t.topic_id AND lt.slug <> 'mention'
{where}
GROUP BY t.topic_id
"""


def load_topic_stat(ctx: Context, unit, payload) -> int:
    """TOPIC_STAT is derived: per topic, the ref-topic links that are not mentions, to library text (num_text_links) and
    to sheets (num_sheet_links), exactly `Topic.recount_sources`. It is rebuilt from the loaded links, and compared with
    the `numSources` / `numSourceSheets` Mongo stores (which are only as fresh as the last link change)."""
    with ctx.conn.cursor() as cur:
        cur.execute("DELETE FROM topic_stat")
        cur.execute(
            "INSERT INTO topic_stat (topic_id, num_text_links, num_sheet_links) " + TOPIC_STAT_SELECT.format(where="")
        )
        cur.execute(
            "SELECT t.slug, s.num_text_links, s.num_sheet_links FROM topic_stat s JOIN django_topics_topic t USING (topic_id)"
        )
        pg = {slug: (a, b) for slug, a, b in cur.fetchall()}
    differ = 0
    ex = []
    for d in ctx.mongo.topics.find({}, {"slug": 1, "numSources": 1, "numSourceSheets": 1}):
        got = pg.get(d["slug"])
        if got is None:
            continue
        want = (d.get("numSources", 0), d.get("numSourceSheets", 0))
        if got != want:
            differ += 1
            if len(ex) < 5:
                ex.append({"slug": d["slug"], "pg": got, "mongo_stored": want})
    st = get_state(ctx)
    count(ctx, "topic_stat_rows", len(pg))
    count(ctx, "topic_stat_differs_from_stored_numSources", differ)
    if differ:
        st.P(
            "topic_stat_differs_from_stored",
            "topics",
            {"topics": differ, "examples": ex},
            entity="topic_stat",
            severity="info",
        )
    return len(pg)


def truncate(ctx: Context):
    """Empties ref-topic links (descriptions, targets, subtype rows, base rows), work_author, topic_stat and the
    parasha anchors of the topics. Topics themselves are the topics loader's."""
    ctx.execute("DELETE FROM ref_topic_link_description")
    ctx.execute(
        "DELETE FROM resource_target WHERE external_resource_id IN (SELECT external_resource_id FROM ref_topic_link)"
    )
    ctx.execute("DELETE FROM ref_topic_link")
    ctx.execute("DELETE FROM external_resource WHERE kind = 'ref_topic_link'")
    ctx.execute("DELETE FROM work_author")
    ctx.execute("DELETE FROM topic_stat")
    ctx.execute("UPDATE django_topics_topic SET parasha_anchor_id = NULL WHERE parasha_anchor_id IS NOT NULL")
    ctx.execute(f"DELETE FROM {SIDE_SCHEMA}.sample_state WHERE domain = 'ref_topic_links'")


ID_ENTITIES: list[str] = []


def load(ctx: Context):
    st = get_state(ctx)
    batch_docs = int(ctx.options.extra.get("batch_docs") or 3000)
    only = ctx.options.extra.get("only")
    only = {x.strip() for x in only.split(",")} if only else None

    def want(step):
        return only is None or step in only

    if want("parasha_anchors"):
        ctx.run_units([("parasha_anchors", None)], load_parasha_anchors, total=1, label="parasha anchors")
    if want("work_author"):
        ctx.run_units([("work_author", None)], load_work_author, total=1, label="work_author")
    if want("links"):
        titles = ctx.options.titles or None
        q = {"class": "refTopic", **title_prefix_query("ref", titles)}
        n = ctx.mongo.topic_links.count_documents(q)
        started = time.time()
        res = ctx.run_units(
            stream_units(
                ctx, "topic_links", "links", q, batch_docs, projection={"expandedRefs": 0}, limit=ctx.options.limit
            ),
            load_link_batch,
            total=max(1, -(-n // batch_docs)),
            label="link batches",
        )
        t = st.targets
        ctx.log(
            f"links: {dict(res)} in {(time.time() - started) / 60:.1f} min; {t.misses:,} distinct refs resolved, "
            f"{t.hits:,} cache hits"
        )
    if want("topic_stat"):
        ctx.run_units([("topic_stat", None)], load_topic_stat, total=1, label="topic_stat")
    if not ctx.options.validate_only:
        ctx.reset_sequences(["external_resource", "anchor"])


def reconcile(ctx: Context) -> list[dict]:
    q = {"class": "refTopic"}
    rows = [
        {
            "table": "ref_topic_link",
            "mongo": ctx.mongo.topic_links.count_documents(q),
            "pg": ctx.table_count("ref_topic_link"),
        },
        {
            "table": "ref_topic_link to library text",
            "mongo": ctx.mongo.topic_links.count_documents({**q, "is_sheet": False}),
            "pg": ctx.table_count(
                "resource_target",
                "WHERE sheet_id IS NULL AND external_resource_id IN (SELECT external_resource_id FROM ref_topic_link)",
            ),
        },
        {
            "table": "ref_topic_link to sheets",
            "mongo": ctx.mongo.topic_links.count_documents({**q, "is_sheet": True}),
            "pg": ctx.table_count(
                "resource_target",
                "WHERE sheet_id IS NOT NULL AND external_resource_id IN (SELECT external_resource_id FROM ref_topic_link)",
            ),
        },
        {
            "table": "ref_topic_link with charLevelData",
            "mongo": ctx.mongo.topic_links.count_documents({**q, "charLevelData": {"$exists": True}}),
            "pg": ctx.table_count(
                "resource_target",
                "WHERE matched_text IS NOT NULL AND external_resource_id IN (SELECT external_resource_id FROM ref_topic_link)",
            ),
        },
        {
            "table": "  of which offsets converted",
            "mongo": None,
            "pg": ctx.table_count(
                "resource_target",
                "WHERE start_offset IS NOT NULL AND external_resource_id IN (SELECT external_resource_id FROM ref_topic_link)",
            ),
        },
        {
            "table": "ref_topic_link_description",
            "mongo": sum(
                len(d["descriptions"])
                for d in ctx.mongo.topic_links.find({**q, "descriptions": {"$exists": True}}, {"descriptions": 1})
            ),
            "pg": ctx.table_count("ref_topic_link_description"),
        },
        {
            "table": "external_resource kind ref_topic_link",
            "mongo": None,
            "pg": ctx.table_count("external_resource", "WHERE kind = 'ref_topic_link'"),
        },
        {
            "table": "topics with parasha_anchor_id",
            "mongo": ctx.mongo.topics.count_documents({"ref": {"$exists": True}}),
            "pg": ctx.table_count("django_topics_topic", "WHERE parasha_anchor_id IS NOT NULL"),
        },
        {
            "table": "work_author",
            "mongo": sum(len(d.get("authors") or []) for d in ctx.mongo.index.find({}, {"authors": 1})),
            "pg": ctx.table_count("work_author"),
        },
        {"table": "topic_stat", "mongo": ctx.mongo.topics.count_documents({}), "pg": ctx.table_count("topic_stat")},
        {"table": "anchor (all, shared)", "mongo": None, "pg": ctx.table_count("anchor")},
    ]
    return rows


def report_sections(ctx: Context, domain: str) -> list[str]:
    return detail_totals_report(ctx, domain)
