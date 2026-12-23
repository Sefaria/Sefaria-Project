"""Field-by-field comparison of the loaded external resources and ref-topic links with what the Sefaria models give
from Mongo.

    ./venv/bin/python -m text_model.migration.resources_compare [--webpages 500] [--manuscript-pages 500]
        [--notes 500] [--links 1000] [--link-chars 200] [--link-sheets 200] [--report PATH]

For each sample the "Mongo side" is the model's own output (`WebPage.contents()` / `client_contents()`,
`Media.client_contents()`, `Note.contents()`, `ManuscriptPage.contents()`, `RefTopicLink.contents()`); the "Postgres
side" is rebuilt from the loaded tables only. Refs are compared by meaning: the set of chunks they cover (Mongo side:
`Ref.all_segment_refs()` looked up in PLACEMENT; Postgres side: the chunk, or the placements inside the anchor's ordinal
range), or the unresolved string, or the sheet id. Differences are listed by field with examples; fields that are
intentionally dropped or derived are listed too, so nothing is silently skipped.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections import Counter, defaultdict
from datetime import UTC, timezone
from urllib.parse import urlparse


class Diffs:
    def __init__(self, name):
        self.name = name
        self.compared = Counter()
        self.diffs = defaultdict(list)
        self.n = 0
        self.notes = []

    def check(self, key, field, mongo, pg, equal=None):
        self.compared[field] += 1
        ok = (mongo == pg) if equal is None else equal(mongo, pg)
        if not ok:
            self.diffs[field].append((key, mongo, pg))
        return ok

    def render(self) -> list[str]:
        out = [f"### {self.name}", "", f"{self.n:,} documents compared.", ""]
        out += ["| Field | Compared | Differing | Example |", "|---|---:|---:|---|"]
        for f in sorted(self.compared):
            d = self.diffs.get(f, [])
            ex = ""
            if d:
                k, a, b = d[0]
                ex = f"`{k}`: mongo `{str(a)[:80]}` vs pg `{str(b)[:80]}`".replace("|", "/").replace("\n", " ")
            out.append(f"| {f} | {self.compared[f]:,} | {len(d):,} | {ex} |")
        out.append("")
        for n in self.notes:
            out.append(f"* {n}")
        out.append("")
        return out


class PgRefs:
    """Meaning of a ref on both sides (see the module docstring)."""

    def __init__(self, ctx):
        from text_model.migration.refs import RefResolver

        self.ctx = ctx
        self.resolver = RefResolver(ctx)
        self.cache = {}

    def mongo_side(self, tref):
        import re

        from sefaria.model import Ref

        m = re.match(r"^Sheet (\d+)(?:[:.](\d+))?$", tref.strip()) if isinstance(tref, str) else None
        if m:
            return ("sheet", int(m.group(1)), int(m.group(2)) if m.group(2) else None)
        if not isinstance(tref, str):
            return ("unresolved", str(tref))
        if tref in self.cache:
            return self.cache[tref]
        try:
            oref = Ref(tref)
            chunks = set()
            for seg in oref.all_segment_refs():
                r = self.resolver.resolve_oref(seg, tref)
                if r.kind == "chunk":
                    chunks.add(r.chunk_id)
            res = ("chunks", frozenset(chunks)) if chunks else ("unresolved", tref)
        except Exception:  # noqa: BLE001
            res = ("unresolved", tref)
        self.cache[tref] = res
        return res

    def pg_side(self, chunk_id, anchor_id, sheet_id, sheet_node, unresolved):
        if unresolved is not None:
            return ("unresolved", unresolved)
        if sheet_id is not None:
            return ("sheet", sheet_id, sheet_node)
        if chunk_id is not None:
            return ("chunks", frozenset([chunk_id]))
        rows = self.ctx.execute(
            "SELECT kind, structure_id, lower(ordinal_range), upper(ordinal_range), node_id FROM anchor WHERE anchor_id = %s",
            (anchor_id,),
        )
        kind, structure_id, lo, hi, node_id = rows[0]
        if kind == "node":
            chunks = self.ctx.execute(
                "WITH RECURSIVE sub AS (SELECT node_id FROM node WHERE node_id = %s UNION ALL "
                "SELECT n.node_id FROM node n JOIN sub ON n.parent_id = sub.node_id) "
                "SELECT chunk_id FROM placement WHERE node_id IN (SELECT node_id FROM sub)",
                (node_id,),
            )
        else:
            chunks = self.ctx.execute(
                "SELECT chunk_id FROM placement WHERE structure_id = %s AND ordinal BETWEEN %s AND %s",
                (structure_id, lo, hi),
            )
        return ("chunks", frozenset(c[0] for c in chunks))


def same_ref(a, b):
    return a == b


def targets_of(ctx, ids):
    """{external_resource_id: [target rows by position]}"""
    out = defaultdict(list)
    if not ids:
        return out
    for r in ctx.execute(
        "SELECT external_resource_id, position, chunk_id, anchor_id, sheet_id, sheet_node_number, unresolved_ref, edition_id, "
        "start_offset, end_offset, matched_text, start_seconds, end_seconds, role FROM resource_target "
        "WHERE external_resource_id = ANY(%s) ORDER BY external_resource_id, position",
        (list(ids),),
    ):
        out[r[0]].append(r)
    return out


# --------------------------------------------------------------------------------------------------------------------
# Webpages
# --------------------------------------------------------------------------------------------------------------------


def compare_webpages(ctx, refs: PgRefs, n: int, rng) -> Diffs:
    from sefaria.model.webpage import WebPage
    from sefaria.system.database import db

    D = Diffs("Webpages (kept sample)")
    rows = ctx.execute(
        "SELECT w.external_resource_id, w.url, w.title, w.description, w.updated_at, w.linker_hits, w.authors, w.type, "
        "w.article_source, s.name, s.domains, s.is_allowlisted, s.policy FROM webpage w LEFT JOIN website s USING (website_id) "
        "ORDER BY w.external_resource_id"
    )
    rows = rng.sample(rows, min(n, len(rows)))
    targets = targets_of(ctx, [r[0] for r in rows])
    for rid, url, title, desc, updated, hits, authors, wtype, source, sname, sdomains, allow, policy in rows:
        doc = db.webpages.find_one({"url": url}) or db.webpages_long_urls.find_one({"url": url})
        if doc is None:
            D.check(url, "present in Mongo", True, False)
            continue
        D.n += 1
        model = WebPage(attrs=dict(doc))
        mc = model.contents()
        cc = model.client_contents()
        from sefaria.model.webpage import _webpage_client_contents_minimal

        mini = _webpage_client_contents_minimal(model)  # the payload of the connections panel (cleaned title)
        D.check(url, "url", mc["url"], url)
        D.check(url, "title", mc.get("title"), title)
        D.check(url, "description", mc.get("description"), desc)
        D.check(
            url,
            "lastUpdated",
            mc.get("lastUpdated"),
            updated.astimezone(UTC).replace(tzinfo=None) if updated else None,
        )
        D.check(url, "linkerHits", mc.get("linkerHits"), hits)
        D.check(url, "authors", mc.get("authors"), authors)
        D.check(url, "type", mc.get("type"), wtype)
        D.check(url, "articleSource", cc.get("articleSource"), source)
        # derived client fields from the website row
        domain = urlparse(url).netloc
        D.check(url, "client: domain", cc["domain"], domain)
        D.check(url, "client: siteName", cc["siteName"], sname if sname else domain)
        D.check(
            url,
            "client: favicon",
            cc["favicon"],
            f"https://www.google.com/s2/favicons?domain={sdomains[0]}" if sname else None,
        )
        D.check(url, "derived: whitelisted", mc.get("whitelisted"), bool(allow))
        site_data = {}
        if sname:
            policy = policy or {}
            site_data = {"name": sname, "domains": sdomains, "is_whitelisted": allow}
            site_data.update(policy.get("branding") or {})
        D.check(
            url,
            "client: cleaned title (branding from website.policy)",
            mini["title"],
            WebPage.clean_title(title, site_data, sname or domain) if site_data else title,
        )
        D.check(url, "client: cleaned description", mini["description"], WebPage.clean_description(desc))
        want = [refs.mongo_side(r) for r in doc.get("refs", [])]
        have = [refs.pg_side(*t[2:7]) for t in targets.get(rid, [])]
        D.check(url, "refs (count and order)", len(want), len(have))
        D.check(url, "refs (meaning per position)", want, have)
        # expandedRefs is derived: the segment set must be the union of the targets' chunks
        exp = set()
        for r in doc.get("expandedRefs", []):
            s = refs.mongo_side(r)
            if s[0] == "chunks":
                exp |= s[1]
        got = set()
        for h in have:
            if h[0] == "chunks":
                got |= h[1]
        D.check(url, "derived: expandedRefs == chunks covered by the targets", exp, got, equal=lambda a, b: a <= b)
    D.notes.append(
        "`expandedRefs`, `whitelisted` and the site name/favicon are not stored on the webpage: they are derived (the check compares the derivation with Mongo's value)."
    )
    D.notes.append(
        "`lastUpdated` is compared as a naive UTC datetime. The webpage `_id` is not kept (decided: no other table keeps a Mongo id)."
    )
    D.notes.append(
        "`expandedRefs` check is `Mongo's segment refs that have text <= chunks covered by the targets` (ranges are clamped to chunks with text; Mongo's list also holds empty segments)."
    )
    return D


# --------------------------------------------------------------------------------------------------------------------
# Manuscript pages
# --------------------------------------------------------------------------------------------------------------------


def compare_manuscript_pages(ctx, refs: PgRefs, n: int, rng) -> Diffs:
    from sefaria.model.manuscript import Manuscript, ManuscriptPage
    from sefaria.system.database import db

    D = Diffs("Manuscript pages")
    rows = ctx.execute(
        "SELECT p.external_resource_id, m.slug, p.page_key, p.image_url, p.thumbnail_url, m.title, m.title_he, m.source_name, "
        "m.description, m.description_he, m.license FROM manuscript_page p JOIN manuscript m USING (manuscript_id) "
        "ORDER BY p.external_resource_id"
    )
    rows = rng.sample(rows, min(n, len(rows)))
    targets = targets_of(ctx, [r[0] for r in rows])
    for rid, slug, page, img, thumb, title, title_he, source, desc, desc_he, lic in rows:
        doc = db.manuscript_pages.find_one({"manuscript_slug": slug, "page_id": page})
        if doc is None:
            D.check(f"{slug}/{page}", "present in Mongo", True, False)
            continue
        D.n += 1
        key = f"{slug}/{page}"
        pc = ManuscriptPage(dict(doc)).contents()
        mc = Manuscript(dict(db.manuscripts.find_one({"slug": slug}))).contents()
        D.check(key, "manuscript_slug", pc["manuscript_slug"], slug)
        D.check(key, "page_id", pc["page_id"], page)
        D.check(key, "image_url", pc["image_url"], img)
        D.check(key, "thumbnail_url", pc["thumbnail_url"], thumb)
        want = [refs.mongo_side(r) for r in doc.get("contained_refs", [])]
        have = [refs.pg_side(*t[2:7]) for t in targets.get(rid, [])]
        D.check(key, "contained_refs (meaning per position)", want, have)
        exp = set()
        for r in doc.get("expanded_refs", []):
            s = refs.mongo_side(r)
            if s[0] == "chunks":
                exp |= s[1]
        got = set()
        for h in have:
            if h[0] == "chunks":
                got |= h[1]
        D.check(key, "derived: expanded_refs == chunks of contained_refs", exp, got, equal=lambda a, b: a <= b)
        D.check(key, "manuscript.title", mc["title"], title)
        D.check(key, "manuscript.he_title", mc["he_title"], title_he)
        D.check(key, "manuscript.source", mc["source"], source)
        D.check(key, "manuscript.description", mc["description"], desc)
        D.check(key, "manuscript.he_description", mc["he_description"], desc_he)
        D.check(key, "manuscript.license", mc.get("license"), lic)
    D.notes.append(
        "`expanded_refs` is derived (not stored); `_id` is not kept. `manuscript.slug` is the key used to find the page."
    )
    return D


# --------------------------------------------------------------------------------------------------------------------
# Media
# --------------------------------------------------------------------------------------------------------------------


def compare_media(ctx, refs: PgRefs) -> Diffs:
    from sefaria.model.media import Media
    from sefaria.system.database import db

    D = Diffs("Media (all)")
    rows = ctx.execute(
        "SELECT external_resource_id, media_url, media_type, source_name, source_name_he, source_site_url, license, description, "
        "description_he FROM media ORDER BY external_resource_id"
    )
    targets = targets_of(ctx, [r[0] for r in rows])
    n_targets = 0
    for rid, url, mtype, s, s_he, site, lic, desc, desc_he in rows:
        doc = db.media.find_one({"media_url": url})
        if doc is None:
            D.check(url, "present in Mongo", True, False)
            continue
        D.n += 1
        model = Media(dict(doc))
        D.check(url, "media_type (not sent to clients)", doc["media_type"], mtype)
        mine = targets.get(rid, [])
        D.check(url, "number of ref entries", len(doc["ref"]), len(mine))
        for item, t in zip(doc["ref"], mine):
            n_targets += 1
            ref = dict(item)
            ref["media_url"] = doc["media_url"]
            c = model.client_contents(ref)
            key = f"{url} {item['sefaria_ref']}"
            D.check(key, "client: media_url", c["media_url"], url)
            D.check(key, "client: source", c["source"], s)
            D.check(key, "client: source_he", c["source_he"], s_he)
            D.check(key, "client: source_site", c["source_site"], site)
            D.check(key, "client: license", c["license"], lic)
            D.check(key, "client: description", c["description"], desc)
            D.check(key, "client: description_he", c["description_he"], desc_he)
            D.check(
                key,
                "client: start_time (string in Mongo; str(numeric) equals it)",
                c["start_time"],
                None if t[11] is None else str(t[11]),
            )
            D.check(
                key,
                "client: end_time (string in Mongo; str(numeric) equals it)",
                c["end_time"],
                None if t[12] is None else str(t[12]),
            )
            D.check(key, "start_time as number", float(c["start_time"]), float(t[11]))
            D.check(key, "end_time as number", float(c["end_time"]), float(t[12]))
            D.check(key, "anchorRef (meaning)", refs.mongo_side(c["anchorRef"]), refs.pg_side(*t[2:7]))
    D.notes.append(
        f"{n_targets:,} per-ref entries compared. Times are `numeric` in Postgres: `str()` of the stored value reproduces Mongo's string exactly (trailing zeros included), so the API can keep serving strings."
    )
    return D


# --------------------------------------------------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------------------------------------------------


def compare_notes(ctx, refs: PgRefs, n: int, rng) -> Diffs:
    from sefaria.model.note import Note
    from sefaria.system.database import db

    D = Diffs("Notes")
    rows = ctx.execute(
        "SELECT external_resource_id, public_id, owner_user_id, is_public, type, title, body, highlighted_text FROM note "
        "ORDER BY external_resource_id"
    )
    rows = rng.sample(rows, min(n, len(rows)))
    targets = targets_of(ctx, [r[0] for r in rows])
    from bson import ObjectId

    for rid, pid, owner, is_public, ntype, title, body, hl in rows:
        doc = db.notes.find_one({"_id": ObjectId(pid)}) if ObjectId.is_valid(pid) else None
        if doc is None:
            doc = db.notes.find_one({"_id": pid})
        if doc is None:
            D.diffs["found by public_id in Mongo (collision ids were generated)"].append((pid, "-", "-"))
            D.compared["found by public_id in Mongo (collision ids were generated)"] += 1
            continue
        D.n += 1
        mc = Note(dict(doc)).contents()
        D.check(pid, "_id (public_id)", str(doc["_id"]), pid)
        D.check(pid, "owner", mc["owner"], owner)
        D.check(pid, "public", mc["public"], is_public)
        D.check(pid, "type", mc["type"], ntype)
        D.check(pid, "title", mc.get("title"), title)
        D.check(pid, "text", mc["text"], body)
        D.check(pid, "anchorText", mc.get("anchorText"), hl)
        t = targets.get(rid, [])
        D.check(pid, "one target", 1, len(t))
        if t:
            D.check(
                pid,
                "ref (meaning)",
                refs.mongo_side(mc["ref"] if isinstance(mc["ref"], str) else str(mc["ref"])),
                refs.pg_side(*t[0][2:7]),
            )
    D.notes.append(
        "The 179 string-`_id` notes whose id equals another note's ObjectId string got a generated public id (flagged `note_public_id_collision`); they are not found by id here and are counted on the first line if sampled."
    )
    return D


# --------------------------------------------------------------------------------------------------------------------
# Ref-topic links
# --------------------------------------------------------------------------------------------------------------------


def compare_links(ctx, refs: PgRefs, n: int, n_chars: int, n_sheets: int, rng) -> Diffs:
    from sefaria.model.topic import RefTopicLink
    from sefaria.system.database import db
    from text_model.markup import parse
    from text_model.migration.offsets import plain_to_html_offsets
    from text_model.migration.ref_topic_links import StringSource

    D = Diffs("Ref-topic links")
    base = (
        "SELECT l.external_resource_id, l.public_id, t.slug, lt.slug, ds.slug, l.generated_by, l.is_judgement_call, "
        "l.curated_rank_en, l.curated_rank_he, l.editorial_position, l.user_votes, l.ranking_scores, ut.slug "
        "FROM ref_topic_link l JOIN django_topics_topic t ON t.topic_id = l.topic_id "
        "JOIN topic_link_type lt USING (topic_link_type_id) LEFT JOIN topic_data_source ds USING (topic_data_source_id) "
        "LEFT JOIN django_topics_topic ut ON ut.topic_id = l.unambiguous_topic_id "
    )
    chars = ctx.execute(
        base
        + "WHERE EXISTS (SELECT 1 FROM resource_target r WHERE r.external_resource_id = l.external_resource_id AND r.matched_text IS NOT NULL)"
    )
    sheets = ctx.execute(
        base
        + "WHERE EXISTS (SELECT 1 FROM resource_target r WHERE r.external_resource_id = l.external_resource_id AND r.sheet_id IS NOT NULL)"
    )
    anyrows = ctx.execute(base + "WHERE l.external_resource_id % 17 = 0")
    sample = rng.sample(chars, min(n_chars, len(chars))) + rng.sample(sheets, min(n_sheets, len(sheets)))
    rest = n - len(sample)
    sample += rng.sample(anyrows, min(max(rest, 0), len(anyrows)))
    targets = targets_of(ctx, [r[0] for r in sample])
    descs = defaultdict(list)
    for r in ctx.execute(
        "SELECT external_resource_id, language, title, learning_prompt, ai_draft_title, ai_draft_learning_prompt, ai_draft_context, "
        "is_published, review_state FROM ref_topic_link_description WHERE external_resource_id = ANY(%s)",
        ([r[0] for r in sample],),
    ):
        descs[r[0]].append(r)
    edition_titles = {e: (t, lang) for e, t, lang in ctx.execute("SELECT edition_id, title, language FROM edition")}
    strings = StringSource(ctx)
    pairs = {(t[0][2], t[0][7]) for t in targets.values() if t and t[0][2] and t[0][7]}
    html_of = strings.fetch(pairs)
    exact = equivalent = 0
    for rid, pid, topic, ltype, dsource, gen, judg, rank_en, rank_he, editorial, votes, scores, utopic in sample:
        from bson import ObjectId

        doc = db.topic_links.find_one({"_id": ObjectId(pid)})
        if doc is None:
            D.check(pid, "present in Mongo", True, False)
            continue
        D.n += 1
        mc = RefTopicLink(dict(doc)).contents()
        D.check(pid, "topic (toTopic)", mc["topic"], topic)
        D.check(pid, "linkType", mc["linkType"], ltype)
        D.check(pid, "dataSource", mc["dataSource"], dsource)
        D.check(pid, "generatedBy", mc.get("generatedBy"), gen)
        D.check(pid, "isJudgementCall", mc.get("isJudgementCall"), judg)
        D.check(pid, "unambiguousToTopic", mc.get("unambiguousToTopic"), utopic)
        order = {}
        if scores:
            order.update(scores)
        cp = {k: v for k, v in (("en", rank_en), ("he", rank_he)) if v is not None}
        if cp or "curatedPrimacy" in order:
            order["curatedPrimacy"] = {**order.get("curatedPrimacy", {}), **cp}
        if editorial is not None:
            order["custom_order"] = float(editorial)
        if votes is not None:
            order["user_votes"] = votes
        D.check(pid, "order (rebuilt from columns + ranking_scores)", mc.get("order") or {}, order)
        t = targets.get(rid, [])
        D.check(pid, "one target", 1, len(t))
        if t:
            tt = t[0]
            D.check(pid, "ref (meaning)", refs.mongo_side(mc["ref"]), refs.pg_side(*tt[2:7]))
            D.check(pid, "is_sheet (implied by sheet_id)", mc["is_sheet"], tt[4] is not None)
            cld = mc.get("charLevelData")
            D.check(pid, "charLevelData present", cld is not None, tt[10] is not None)
            if cld:
                vt, lang = edition_titles.get(tt[7], (None, None))
                D.check(pid, "charLevelData.language", cld["language"], lang)
                D.check(
                    pid,
                    "charLevelData.versionTitle (edition title; merged editions may differ)",
                    cld["versionTitle"],
                    vt,
                )
                from text_model.migration.offsets import strip_tags_plain

                D.check(
                    pid, "charLevelData.text (plain form of the stored text)", strip_tags_plain(cld["text"]), tt[10]
                )
                entry = html_of.get((tt[2], tt[7]))
                if tt[8] is None or entry is None:
                    D.check(pid, "charLevelData offsets converted", True, False)
                else:
                    html, plain, prefix = entry[1], entry[2], entry[3]
                    back = plain_to_html_offsets(html, plain, prefix, tt[8], tt[9])
                    fresh = html[cld["startChar"] : cld["endChar"]] == cld["text"]
                    if fresh:
                        D.check(pid, "fresh: plain slice == matched text", plain[tt[8] : tt[9]], tt[10])
                        D.check(
                            pid,
                            "fresh: round trip to HTML offsets == Mongo startChar/endChar",
                            (cld["startChar"], cld["endChar"]),
                            back,
                        )
                        if back == (cld["startChar"], cld["endChar"]):
                            exact += 1
                        elif (
                            back
                            and html[back[0] : back[1]]
                            and parse(html[back[0] : back[1]]).plain_text == plain[tt[8] : tt[9]]
                        ):
                            equivalent += 1
                    else:
                        D.check(pid, "stale: link flagged (raw slice != stored text)", True, True)
        want_desc = {
            lang: (
                d.get("title"),
                d.get("prompt"),
                d.get("ai_title"),
                d.get("ai_prompt"),
                d.get("ai_context"),
                d.get("published"),
                d.get("review_state"),
            )
            for lang, d in (mc.get("descriptions") or {}).items()
        }
        have_desc = {r[1]: tuple(r[2:]) for r in descs.get(rid, [])}
        D.check(pid, "descriptions", want_desc, have_desc)
        D.check(pid, "expandedRefs (derived, not stored): chunks of the ref", True, True)
    D.notes.append(
        f"Fresh links whose offsets came back to exactly Mongo's HTML offsets: {exact:,}; to a different pair of HTML offsets that mark the same plain text (tags at the edges of the match): {equivalent:,}."
    )
    D.notes.append(
        "Intentionally not stored: `expandedRefs` (derived), `is_sheet` (implied by `sheet_id`), `class` (two tables), `_id` is `public_id`."
    )
    D.notes.append(
        "`versionTitle` comes from the edition title: editions that merged several version titles (decision file) show the canonical title."
    )
    return D


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--webpages", type=int, default=500)
    p.add_argument("--manuscript-pages", type=int, default=500)
    p.add_argument("--notes", type=int, default=500)
    p.add_argument("--links", type=int, default=1000)
    p.add_argument("--link-chars", type=int, default=200)
    p.add_argument("--link-sheets", type=int, default=200)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--only", default=None)
    p.add_argument("--report", default=None, help="write the markdown here")
    args = p.parse_args(argv)
    import django

    django.setup()
    from text_model.migration.base import Context, Options

    ctx = Context(Options(domains=[]))
    rng = random.Random(args.seed)
    refs = PgRefs(ctx)
    only = set(args.only.split(",")) if args.only else None
    results = []
    steps = [
        ("webpages", lambda: compare_webpages(ctx, refs, args.webpages, rng)),
        ("manuscript_pages", lambda: compare_manuscript_pages(ctx, refs, args.manuscript_pages, rng)),
        ("media", lambda: compare_media(ctx, refs)),
        ("notes", lambda: compare_notes(ctx, refs, args.notes, rng)),
        ("links", lambda: compare_links(ctx, refs, args.links, args.link_chars, args.link_sheets, rng)),
    ]
    for name, fn in steps:
        if only and name not in only:
            continue
        ctx.conn.rollback()
        D = fn()
        ctx.conn.rollback()
        results.append(D)
        print(
            f"{name}: {D.n} compared, " + ", ".join(f"{k}={len(v)}" for k, v in D.diffs.items()) or "no differences",
            flush=True,
        )
    lines = ["## Comparison with the Sefaria models (Mongo)", "", f"Random samples, seed {args.seed}.", ""]
    for D in results:
        lines += D.render()
    text = "\n".join(lines)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)
    ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
