"""External-resource writes on Postgres (step 4, writes, second half; complete-model.md Decided 63).

`WebPage`, `WebSite`, `Manuscript`, `ManuscriptPage`, `Media`, `Guide` and `Passage` saves and deletes write
EXTERNAL_RESOURCE + RESOURCE_TARGET and their subtype tables (WEBPAGE, WEBSITE, MANUSCRIPT, MANUSCRIPT_PAGE, MEDIA,
GUIDE), or PASSAGE + ANCHOR + MATCH_TEMPLATE, inside a write unit. A saved resource gets the rows a loaded one gets:
the save runs the loader's own mappers on the one document (`text_model.migration.resources`: `map_webpage`,
`map_website`, `map_manuscript`, `map_manuscript_page`, `map_media`, `map_guide`; the passage rules of
`text_model.migration.links.load_passages`), and its targets are the loader's (`resource_lib.target_of`,
`target_row`, the same problem codes), resolved with the write path's resolver (`write_text.WriteRefResolver`:
placements with text only).

What differs from the loader, and why:

* **A target at one segment without text gets a chunk placed there without text** (`write_links._segment_without_text`),
  as a link end does: a resource is found by the chunks of its refs, and must be found when the text comes. Any
  other target that cannot be resolved keeps its ref as written (`unresolved_ref`), as at load, and is recorded.
* **Ids.** A resource keeps its integer id on an update (its subtype row is updated and its targets rewritten). A new
  resource gets a fresh id and no id-map row (it has no MongoDB source).
* **Derived fields are not stored**: `expandedRefs` / `expanded_refs` / `ref_list` are computed from the targets on
  read, webpage `whitelisted` from the site, website `num_webpages` from the pages (as at load). A field the loader
  does not keep (webpage `body`, passage `same_as`) is not stored either, and is recorded (`unknown_field`, as at
  load: `passage_same_as_dropped`).
* **Instants** (`lastUpdated`) are MongoDB's: naive UTC, millisecond precision (pymongo truncates microseconds).
* **Uniqueness the schema states** (`webpage` md5(url), `manuscript.slug`, `(manuscript_id, page_key)`,
  `passage.anchor_id`; immediate constraints) is caught inside a savepoint and raises `DuplicateRecordError`.
"""

from __future__ import annotations

import datetime

import psycopg2
import psycopg2.errors
from psycopg2.extras import Json

PASSAGE_TYPES = ("Mishnah", "Sugya", "passage", "biblical-story")


# ---------------------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------------------


def _context(unit, domain="resources"):
    from text_model.migration.resource_lib import Flagger
    from text_model.repository.write_loader import DocMongo, WriteContext

    ctx = WriteContext(unit, DocMongo(), [], domain=domain)
    return ctx, Flagger(ctx)


def mongo_instant(value):
    """A datetime as MongoDB keeps it (naive UTC, milliseconds), made timezone-aware for the timestamptz column."""
    if not isinstance(value, datetime.datetime):
        return value
    if value.tzinfo is not None:
        value = value.astimezone(datetime.UTC).replace(tzinfo=None)
    value = value.replace(microsecond=value.microsecond // 1000 * 1000)
    return value.replace(tzinfo=datetime.UTC)


def _jsonb(value):
    import json

    return None if value is None else Json(value, dumps=lambda o: json.dumps(o, ensure_ascii=False, default=str))


class _Savepoint:
    """A savepoint around the rows of one record: a unique violation becomes `DuplicateRecordError` and leaves the
    unit's transaction usable (a caller that catches the error carries on, as on MongoDB)."""

    def __init__(self, unit, message):
        self.unit = unit
        self.message = message

    def __enter__(self):
        self.unit.execute("SAVEPOINT resource_write")
        return self

    def __exit__(self, exc_type, exc, tb):
        from sefaria.system.exceptions import DuplicateRecordError

        if exc_type is None:
            self.unit.execute("RELEASE SAVEPOINT resource_write")
            return False
        try:
            self.unit.execute("ROLLBACK TO SAVEPOINT resource_write")
        except psycopg2.Error:
            return False  # the unit's own rollback follows
        if issubclass(exc_type, psycopg2.errors.UniqueViolation):
            raise DuplicateRecordError(self.message) from exc
        return False


def resolve_target(unit, ctx, resolver, tref):
    """The loader's resolution of one target ref, with a chunk placed at a segment without text."""
    from text_model.migration.refs import Resolved
    from text_model.repository.write_links import _segment_without_text

    if not isinstance(tref, str):
        return Resolved("unresolved", repr(tref), "not_a_string")
    resolved = resolver.resolve(tref)
    if resolved.reason == "segment_has_no_text":
        resolved = _segment_without_text(unit, ctx, resolved)
    return resolved


def write_targets(unit, ctx, P, rid, items, entity, owner_key) -> dict:
    """RESOURCE_TARGET rows of one resource. items: [(position, tref, extras)] (extras: role, start_seconds,
    end_seconds, ...). Unresolved refs are kept as written and recorded with the loader's codes. Returns counts by
    kind."""
    from text_model.migration.resource_lib import TARGET_COLUMNS, reason_code, sheet_too_large, target_of, target_row
    from text_model.repository.write_links import _anchor_id
    from text_model.repository.write_text import WriteRefResolver

    resolver = WriteRefResolver(ctx)
    rows = []
    kinds = {"chunk": 0, "anchor": 0, "sheet": 0, "unresolved": 0}
    for pos, tref, extra in items:
        resolved = resolve_target(unit, ctx, resolver, tref)
        t = target_of(resolved)
        anchor_ids = {}
        if t[0] == "anchor":
            anchor_ids[t[1]] = _anchor_id(unit, ctx, resolved)
        if t[0] == "unresolved":
            kinds["unresolved"] += 1
            P(
                f"{entity}_ref_{reason_code(t[1])}",
                str(owner_key),
                {"ref": tref if isinstance(tref, str) else repr(tref), "position": pos, "reason": t[1]},
                entity=entity,
                severity="warning",
            )
        elif sheet_too_large(t):
            kinds["unresolved"] += 1
            P(f"{entity}_sheet_id_out_of_range", str(owner_key), {"ref": tref}, entity="resource")
        else:
            kinds[t[0]] += 1
        rows.append(target_row(rid, pos, t, anchor_ids, tref, **extra))
    unit.copy("resource_target", TARGET_COLUMNS, rows)
    unit.stat("resource_targets", len(rows))
    return kinds


def _resource_row(unit, ctx, kind, rid):
    """The EXTERNAL_RESOURCE id of the record: a new one, or the existing one with its targets cleared."""
    if rid is None:
        rid = ctx.ids.allocate("external_resource", 1)[0]
        unit.execute("INSERT INTO external_resource (external_resource_id, kind) VALUES (%s, %s)", (rid, kind))
        return rid, True
    found = unit.execute("SELECT kind FROM external_resource WHERE external_resource_id = %s", (rid,))
    if not found or found[0][0] != kind:
        msg = f"{kind} {rid} does not exist"
        raise ValueError(msg)
    unit.execute("DELETE FROM resource_target WHERE external_resource_id = %s", (rid,))
    return rid, False


def _int_id(record):
    _id = getattr(record, "_id", None)
    if _id is None:
        return None
    if isinstance(_id, int):
        return _id
    if isinstance(_id, str) and _id.isdigit():
        return int(_id)
    msg = f"{type(record).__name__} id {_id!r} is not a Postgres id"
    raise ValueError(msg)


def delete_resource(rid, kind) -> None:
    """Delete one external resource (its targets, subtype row and base row). Anchors stay (other rows share them)."""
    from text_model.migration.resources import delete_resources
    from text_model.repository.write_unit import write_unit

    with write_unit(f"{kind}_delete") as unit:
        with unit.conn.cursor() as cur:
            delete_resources(cur, [int(rid)], kind)
        unit.stat(f"{kind}_deleted")


def _doc(record):
    return {k: v for k, v in record._saveable_attrs().items() if k != "_id"}


# ---------------------------------------------------------------------------------------------------------------------
# websites and webpages
# ---------------------------------------------------------------------------------------------------------------------


def _site_matcher(unit):
    """The loader's SiteMatcher over the websites as Postgres holds them (id order = MongoDB's natural order at load)."""
    from text_model.migration.resources import SiteMatcher

    rows = unit.execute("SELECT website_id, domains FROM website ORDER BY website_id")
    return SiteMatcher([(wid, [d for d in domains or [] if isinstance(d, str)]) for wid, domains in rows])


def rematch_webpages(unit, domains) -> int:
    """`webpage.website_id` is derived data (the loader's `SiteMatcher`: the first website, in id order, with a
    domain equal to the URL's host or a parent of it), stored, and kept right here: after a website was written or
    deleted, the pages whose URL names one of `domains` (the site's domains before and after) are matched again.
    Checked against its derivation by `webpage_website_differences`. Returns how many pages changed."""
    domains = sorted({d for d in domains or [] if isinstance(d, str) and d})
    if not domains:
        return 0
    matcher = _site_matcher(unit)
    rows = unit.execute(
        "SELECT external_resource_id, url, website_id FROM webpage WHERE "
        + " OR ".join(["strpos(url, %s) > 0"] * len(domains)),
        domains,
    )
    changes = [(rid, matcher.website_id(url)) for rid, url, wid in rows if matcher.website_id(url) != wid]
    unit.execute_values(
        "UPDATE webpage w SET website_id = v.wid FROM (VALUES %s) AS v(id, wid) WHERE w.external_resource_id = v.id",
        changes,
        template="(%s::integer, %s::integer)",
    )
    unit.stat("webpages_rematched", len(changes))
    return len(changes)


def webpage_website_differences(execute, url_like=None) -> list[tuple]:
    """The check of the derived `webpage.website_id`: [(external_resource_id, url, stored, derived)] for every page
    (or the pages whose URL is LIKE `url_like`) whose stored website differs from what the websites give."""
    from text_model.migration.resources import SiteMatcher

    sites = execute("SELECT website_id, domains FROM website ORDER BY website_id")
    matcher = SiteMatcher([(wid, [d for d in domains or [] if isinstance(d, str)]) for wid, domains in sites])
    rows = execute(
        "SELECT external_resource_id, url, website_id FROM webpage" + (" WHERE url LIKE %s" if url_like else ""),
        (url_like,) if url_like else None,
    )
    return [(rid, url, wid, matcher.website_id(url)) for rid, url, wid in rows if matcher.website_id(url) != wid]


def save_webpage(page, is_new) -> int:
    """`WebPage.save` on Postgres. Returns the external_resource_id."""
    from sefaria.system.exceptions import InputError
    from text_model.migration.resources import WEBPAGE_COLUMNS, map_webpage
    from text_model.repository.write_unit import write_unit

    doc = _doc(page)
    rid = None if is_new else _int_id(page)
    doc["_id"] = rid if rid is not None else "new"
    with write_unit(f"webpage:{str(doc.get('url'))[:200]}") as unit:
        ctx, P = _context(unit)
        mapped = map_webpage(doc, P, _site_matcher(unit))
        if mapped is None:
            raise InputError(f"A webpage with url {doc.get('url')!r} cannot be stored")
        row, refs = mapped
        with _Savepoint(unit, f"A webpage with url {row['url']} already exists"):
            rid, created = _resource_row(unit, ctx, "webpage", rid)
            values = (
                row["url"], row["title"], row["description"], mongo_instant(row["updated_at"]), row["linker_hits"],
                row["authors"], row["type"], _jsonb(row["article_source"]), row["website_id"],
            )  # fmt: skip
            if created:
                unit.execute(
                    f"INSERT INTO webpage ({', '.join(WEBPAGE_COLUMNS)}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (rid, *values),
                )
            else:
                unit.execute(
                    "UPDATE webpage SET url = %s, title = %s, description = %s, updated_at = %s, linker_hits = %s, "
                    "authors = %s, type = %s, article_source = %s, website_id = %s WHERE external_resource_id = %s",
                    (*values, rid),
                )
        seen, dup = set(), False
        for tref in refs:
            dup = dup or (isinstance(tref, str) and tref in seen)
            seen.add(tref)
        if dup:
            P("webpage_duplicate_ref", str(rid), None, entity="webpage", severity="info")
        write_targets(unit, ctx, P, rid, [(pos, tref, {}) for pos, tref in enumerate(refs)], "webpage", rid)
        unit.stat("webpages_written")
    return rid


def save_website(site, is_new) -> int:
    """`WebSite.save` on Postgres: WEBSITE by the loader's mapper (`num_webpages` is derived, not stored)."""
    from text_model.migration.resources import map_website
    from text_model.repository.write_unit import write_unit

    doc = _doc(site)
    wid = None if is_new else _int_id(site)
    doc["_id"] = wid if wid is not None else "new"
    with write_unit(f"website:{doc.get('name')}") as unit:
        ctx, P = _context(unit)
        row = map_website(doc, P)
        values = (
            row["name"], row["domains"], row["is_allowlisted"], row["is_linker_installed"], _jsonb(row["policy"]),
            mongo_instant(row["updated_at"]),
        )  # fmt: skip
        before = []
        if wid is None:
            wid = ctx.ids.allocate("website", 1)[0]
            unit.execute(
                "INSERT INTO website (website_id, name, domains, is_allowlisted, is_linker_installed, policy, "
                "updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (wid, *values),
            )
        else:
            before = [d for (ds,) in unit.execute("SELECT domains FROM website WHERE website_id = %s", (wid,))
                      for d in ds or []]  # fmt: skip
            updated = unit.execute(
                "UPDATE website SET name = %s, domains = %s, is_allowlisted = %s, is_linker_installed = %s, "
                "policy = %s, updated_at = %s WHERE website_id = %s RETURNING website_id",
                (*values, wid),
            )
            if not updated:
                msg = f"website {wid} does not exist"
                raise ValueError(msg)
        if sorted(before) != sorted(row["domains"] or []):
            rematch_webpages(unit, [*before, *(row["domains"] or [])])
        unit.stat("websites_written")
    return wid


def delete_website(wid) -> None:
    """`WebSite.delete` on Postgres. Its webpages stay; they are matched again with the websites that are left
    (MongoDB keeps no link from a page to its site: the site is found by domain on read)."""
    from text_model.repository.write_unit import write_unit

    with write_unit("website_delete") as unit:
        gone = unit.execute("DELETE FROM website WHERE website_id = %s RETURNING domains", (int(wid),))
        unit.execute("UPDATE webpage SET website_id = NULL WHERE website_id = %s", (int(wid),))
        rematch_webpages(unit, [d for (ds,) in gone or [] for d in ds or []])


# ---------------------------------------------------------------------------------------------------------------------
# manuscripts and their pages
# ---------------------------------------------------------------------------------------------------------------------


def save_manuscript(manuscript, is_new) -> int:
    from sefaria.system.exceptions import InputError
    from text_model.migration.resources import map_manuscript
    from text_model.repository.write_unit import write_unit

    doc = _doc(manuscript)
    mid = None if is_new else _int_id(manuscript)
    doc["_id"] = mid if mid is not None else "new"
    with write_unit(f"manuscript:{doc.get('slug')}") as unit:
        ctx, P = _context(unit)
        row = map_manuscript(doc, P)
        if row is None:
            raise InputError(f"A manuscript with slug {doc.get('slug')!r} cannot be stored")
        cols = ["slug", "title", "title_he", "source_name", "description", "description_he", "license"]
        with _Savepoint(unit, f"Record with the slug {row['slug']} already exists"):
            if mid is None:
                mid = ctx.ids.allocate("manuscript", 1)[0]
                unit.execute(
                    f"INSERT INTO manuscript (manuscript_id, {', '.join(cols)}) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (mid, *[row[c] for c in cols]),
                )
            else:
                updated = unit.execute(
                    f"UPDATE manuscript SET {', '.join(f'{c} = %s' for c in cols)} WHERE manuscript_id = %s "
                    "RETURNING manuscript_id",
                    (*[row[c] for c in cols], mid),
                )
                if not updated:
                    msg = f"manuscript {mid} does not exist"
                    raise ValueError(msg)
        unit.stat("manuscripts_written")
    return mid


def delete_manuscript(mid) -> None:
    """`Manuscript.delete` on Postgres (its pages were deleted by the cascade that runs before it, as on MongoDB;
    any left go with it)."""
    from text_model.migration.resources import delete_resources
    from text_model.repository.write_unit import write_unit

    with write_unit("manuscript_delete") as unit:
        pages = [r[0] for r in unit.execute("SELECT external_resource_id FROM manuscript_page WHERE manuscript_id = %s",
                                            (int(mid),))]  # fmt: skip
        with unit.conn.cursor() as cur:
            delete_resources(cur, pages, "manuscript_page")
        unit.execute("DELETE FROM manuscript WHERE manuscript_id = %s", (int(mid),))


def save_manuscript_page(page, is_new) -> int:
    from sefaria.system.exceptions import ManuscriptError
    from text_model.migration.resources import map_manuscript_page
    from text_model.repository.write_unit import write_unit

    doc = _doc(page)
    rid = None if is_new else _int_id(page)
    doc["_id"] = rid if rid is not None else "new"
    with write_unit(f"manuscript_page:{doc.get('manuscript_slug')}:{doc.get('page_id')}") as unit:
        ctx, P = _context(unit)
        mids = dict(unit.execute("SELECT slug, manuscript_id FROM manuscript WHERE slug = %s",
                                 (doc.get("manuscript_slug"),)))  # fmt: skip
        mapped = map_manuscript_page(doc, P, mids)
        if mapped is None:
            raise ManuscriptError("Manuscript missing in database or no page_id")
        row, refs = mapped
        with _Savepoint(unit, "Record already exists. Please update existing instead of adding new."):
            rid, created = _resource_row(unit, ctx, "manuscript_page", rid)
            values = (row["manuscript_id"], row["page_key"], row["image_url"], row["thumbnail_url"])
            if created:
                unit.execute(
                    "INSERT INTO manuscript_page (external_resource_id, manuscript_id, page_key, image_url, "
                    "thumbnail_url) VALUES (%s, %s, %s, %s, %s)",
                    (rid, *values),
                )
            else:
                unit.execute(
                    "UPDATE manuscript_page SET manuscript_id = %s, page_key = %s, image_url = %s, thumbnail_url = %s "
                    "WHERE external_resource_id = %s",
                    (*values, rid),
                )
        write_targets(unit, ctx, P, rid, [(pos, tref, {}) for pos, tref in enumerate(refs)], "manuscript_page", rid)
        unit.stat("manuscript_pages_written")
    return rid


# ---------------------------------------------------------------------------------------------------------------------
# media, guides
# ---------------------------------------------------------------------------------------------------------------------


def save_media(media, is_new) -> int:
    from text_model.migration.resources import map_media
    from text_model.repository.write_unit import write_unit

    doc = _doc(media)
    rid = None if is_new else _int_id(media)
    doc["_id"] = rid if rid is not None else "new"
    cols = ["media_url", "media_type", "source_name", "source_name_he", "source_site_url", "license", "description",
            "description_he"]  # fmt: skip
    with write_unit(f"media:{str(doc.get('media_url'))[:200]}") as unit:
        ctx, P = _context(unit)
        row, refs = map_media(doc, P)
        rid, created = _resource_row(unit, ctx, "media", rid)
        if created:
            unit.execute(
                f"INSERT INTO media (external_resource_id, {', '.join(cols)}) VALUES ({', '.join(['%s'] * 9)})",
                (rid, *[row[c] for c in cols]),
            )
        else:
            unit.execute(
                f"UPDATE media SET {', '.join(f'{c} = %s' for c in cols)} WHERE external_resource_id = %s",
                (*[row[c] for c in cols], rid),
            )
        items = [(pos, tref, {"start_seconds": s, "end_seconds": e}) for pos, (tref, s, e) in enumerate(refs)]
        write_targets(unit, ctx, P, rid, items, "media", rid)
        unit.stat("media_written")
    return rid


def save_guide(guide, is_new) -> int:
    from text_model.migration.resources import map_guide
    from text_model.repository.write_unit import write_unit

    doc = _doc(guide)
    rid = None if is_new else _int_id(guide)
    doc["_id"] = rid if rid is not None else "new"
    with write_unit(f"guide:{doc.get('ref')}") as unit:
        ctx, P = _context(unit)
        questions, ref, commentary_refs = map_guide(doc, P)
        rid, created = _resource_row(unit, ctx, "guide", rid)
        if created:
            unit.execute(
                "INSERT INTO guide (external_resource_id, questions) VALUES (%s, %s)", (rid, _jsonb(questions))
            )
        else:
            unit.execute("UPDATE guide SET questions = %s WHERE external_resource_id = %s", (_jsonb(questions), rid))
        items = [(0, ref, {"role": "anchor"})]
        items += [(i, c, {"role": "cited_commentary"}) for i, c in enumerate(commentary_refs, 1)]
        write_targets(unit, ctx, P, rid, items, "guide", rid)
        unit.stat("guides_written")
    return rid


# ---------------------------------------------------------------------------------------------------------------------
# passages
# ---------------------------------------------------------------------------------------------------------------------


def save_passage(passage, is_new) -> int:
    """`Passage.save` on Postgres: PASSAGE (one anchor per passage), its match templates; the loader's rules
    (`links.load_passages`): a chunk is a one-segment range, `same_as` is not stored, a type outside the known ones
    is kept and recorded, a match template naming no linker term is not stored."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import links as loader
    from text_model.repository.write_links import _anchor_id
    from text_model.repository.write_text import WriteRefResolver
    from text_model.repository.write_unit import write_unit

    doc = _doc(passage)
    pid = None if is_new else _int_id(passage)
    key = str(pid) if pid is not None else "new"
    with write_unit(f"passage:{doc.get('full_ref')}") as unit:
        ctx, P = _context(unit, domain="links")
        resolved = WriteRefResolver(ctx).resolve(doc.get("full_ref"))
        ar = loader.as_anchor_resolution(resolved)
        if ar is None:
            raise InputError(f"A passage of {doc.get('full_ref')!r} cannot be stored: {resolved.reason}")
        if doc.get("same_as"):
            P("passage_same_as_dropped", key, {"same_as": repr(doc["same_as"])[:200]}, entity="passage",
              severity="warning")  # fmt: skip
        ptype = doc.get("type")
        if ptype not in loader.POSSIBLE_PASSAGE_TYPES:
            P("passage_unknown_type", key, {"type": repr(ptype)}, entity="passage", severity="warning")
        linker_slugs = None
        templates = []
        for i, mt in enumerate(doc.get("match_templates") or []):
            slugs = mt.get("term_slugs") if isinstance(mt, dict) else None
            scope_value = mt.get("scope") if isinstance(mt, dict) else None
            if (not isinstance(slugs, list) or not slugs or not all(isinstance(s, str) for s in slugs)
                    or scope_value not in (None, "alone", "any")):  # fmt: skip
                P("passage_bad_match_template", key, {"match_template": repr(mt)[:200]}, entity="passage")
                continue
            if linker_slugs is None:
                linker_slugs = {r[0] for r in unit.execute("SELECT slug FROM linker_term WHERE slug = ANY(%s)",
                                                           ([s for m in doc["match_templates"] if isinstance(m, dict)
                                                             for s in m.get("term_slugs") or []],))}  # fmt: skip
            missing = [s for s in slugs if s not in linker_slugs]
            if missing:
                P("passage_unknown_linker_term", key, {"slugs": missing}, entity="passage")
                continue
            templates.append((i, scope_value, slugs))
        anchor_id = _anchor_id(unit, ctx, ar)
        with _Savepoint(unit, f"A passage of {doc.get('full_ref')} already exists"):
            if pid is None:
                pid = ctx.ids.allocate("passage", 1)[0]
                unit.execute("INSERT INTO passage (passage_id, anchor_id, type, source_name) VALUES (%s, %s, %s, %s)",
                             (pid, anchor_id, ptype, doc.get("source")))  # fmt: skip
            else:
                updated = unit.execute(
                    "UPDATE passage SET anchor_id = %s, type = %s, source_name = %s WHERE passage_id = %s "
                    "RETURNING passage_id",
                    (anchor_id, ptype, doc.get("source"), pid),
                )
                if not updated:
                    msg = f"passage {pid} does not exist"
                    raise ValueError(msg)
                unit.execute("DELETE FROM match_template WHERE passage_id = %s", (pid,))
        unit.copy("match_template", ["passage_id", "position", "match_scope", "term_slugs"],
                  [(pid, i, scope, slugs) for i, scope, slugs in templates])  # fmt: skip
        ctx.finish()
        unit.stat("passages_written")
    return pid


def delete_passage(pid) -> None:
    from text_model.repository.write_unit import write_unit

    with write_unit("passage_delete") as unit:
        unit.execute("DELETE FROM match_template WHERE passage_id = %s", (int(pid),))
        unit.execute("DELETE FROM passage WHERE passage_id = %s", (int(pid),))


# ---------------------------------------------------------------------------------------------------------------------
# a deleted work (write_library.delete_work)
# ---------------------------------------------------------------------------------------------------------------------


def detach_targets_into(unit, chunk_ids, anchor_ids) -> int:
    """The targets of webpages, manuscript pages, media, guides and notes that point into a work being deleted keep
    their ref as written (`unresolved_ref`), as MongoDB keeps the resource with its ref string when the index goes (no
    cascade deletes webpages, manuscript pages, media, guides or notes; notes are still read and written in MongoDB,
    the rows here are the loaded copy). Ref-topic links are the topics write path's
    (`write_topics.delete_ref_links_into`). Returns the number of targets detached."""
    from text_model.repository.addresses import AddressResolver

    rows = unit.execute(
        """SELECT rt.resource_target_id, rt.chunk_id, rt.anchor_id, a.kind, a.node_id, a.start_chunk_id, a.end_chunk_id
           FROM resource_target rt JOIN external_resource r USING (external_resource_id)
           LEFT JOIN anchor a ON a.anchor_id = rt.anchor_id
           WHERE r.kind IN ('webpage', 'manuscript_page', 'media', 'guide', 'note')
             AND (rt.chunk_id = ANY(%(c)s) OR rt.anchor_id = ANY(%(a)s))""",
        {"c": list(chunk_ids), "a": list(anchor_ids)},
    )
    if not rows:
        return 0
    chunks = sorted({r[1] for r in rows if r[1] is not None})
    anchors = {r[2]: (r[2], r[3], r[4], r[5], r[6]) for r in rows if r[2] is not None}
    names, anchor_names = AddressResolver(unit.conn).refs_for(chunks, anchors.values())
    updates = []
    for target_id, chunk, anchor, *_ in rows:
        ref = names.get(chunk) if chunk is not None else anchor_names.get(anchor)
        updates.append((target_id, ref if ref is not None else f"<target of a deleted work: {chunk or anchor}>"))
    unit.execute_values(
        "UPDATE resource_target rt SET chunk_id = NULL, anchor_id = NULL, unresolved_ref = v.ref, "
        "html_start_offset = NULL, html_end_offset = NULL, html_matched_text = NULL "
        "FROM (VALUES %s) AS v(id, ref) WHERE rt.resource_target_id = v.id",
        updates,
        template="(%s::integer, %s::text)",
    )
    unit.stat("resource_targets_detached", len(updates))
    return len(updates)


def delete_passages_into(unit, anchor_ids) -> int:
    """Passages anchored in a work being deleted go with it (a passage is its anchor; MongoDB keeps the document with
    a `full_ref` that no longer parses). Returns how many."""
    ids = [r[0] for r in unit.execute("SELECT passage_id FROM passage WHERE anchor_id = ANY(%s)", (list(anchor_ids),))]
    if ids:
        unit.execute("DELETE FROM match_template WHERE passage_id = ANY(%s)", (ids,))
        unit.execute("DELETE FROM passage WHERE passage_id = ANY(%s)", (ids,))
        unit.stat("passages_deleted", len(ids))
    return len(ids)
