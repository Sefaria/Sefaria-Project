"""Topic writes on Postgres (step 4, writes, second half: the `topics` domain proper; complete-model.md Decided 62).

`Topic` (and `PersonTopic` / `AuthorTopic`), `IntraTopicLink`, `RefTopicLink`, `TopicLinkType` and `TopicDataSource`
saves and deletes write TOPIC (`django_topics_topic`), TOPIC_TITLE, TOPIC_ALT_ID, PERSON_TOPIC, TOPIC_LINK,
REF_TOPIC_LINK (+ EXTERNAL_RESOURCE, RESOURCE_TARGET, REF_TOPIC_LINK_DESCRIPTION, ANCHOR), TOPIC_LINK_TYPE and
TOPIC_DATA_SOURCE inside a write unit. A saved row equals a loaded row, because every save runs the loaders' own
mappers on the one document (`text_model.migration.topics`: `map_topic`, `map_topic_link`, `map_link_type`,
`map_data_source`; `ref_topic_links`: `split_order`, `map_description`, `convert_char_level`, `finish_char_level`,
`original_offsets`; `resource_lib.target_of` / `target_row`), with the write path's ref resolver.

Derived data, kept by the write that changes its source, in the same transaction (stored, and checked against its
derivation: `check_topic_stats`, `check_link_pools`):

* TOPIC_STAT of the topics of every ref-topic link written or deleted, and of a new topic, by the loader's own
  statement (`ref_topic_links.TOPIC_STAT_SELECT`, which is `Topic.recount_sources`). A topic document's `numSources` /
  `numSourceSheets` are not written: they are the derivation.
* the `library` / `sheets` pool memberships in the text model's `django_topics_topic_pools` of every topic whose
  ref-topic links changed (`Topic.update_after_link_change`: a pool while the topic has a link of that kind). The
  `django_topics` app's own tables (the default database, keyed by slug; `Topic.get_pools` reads them) are still
  written by the model code as on MongoDB, until that app is switched to these tables (schema-reference.md section 2).

What differs from the loaders, and why:

* **A ref-topic link at one segment without text gets a chunk** placed there without text
  (`write_links._segment_without_text`), as a link end does; any other ref without text is kept as written
  (`unresolved_ref`), as the loader keeps it, and is found by its written prefix.
* **A link keeps its id on an update** (TOPIC_LINK.topic_link_id; REF_TOPIC_LINK.external_resource_id and
  `public_id`); targets and descriptions are rewritten.
* **A deleted topic takes what cannot name a missing topic with it**: its ref-topic links (REF_TOPIC_LINK.topic_id is
  NOT NULL; the loader does not migrate a link whose topic is missing), its titles, alternative ids, person row,
  stats, pool memberships, topics of the day, seasonal rows and WORK_AUTHOR rows. Intra-topic link ends and
  `unambiguous_topic_id` that named it become null (the loader's form of a missing topic). Normally the delete
  notification's cascade (`process_topic_delete`) has deleted the topic's links through the model before.
* **A slug is not looked up as an `_old_slug`** (the loaders' fallback for stale MongoDB data): the model validates
  that the topics a link names exist before it is written.
* **Every statement of a save runs inside a savepoint**, so a caller that catches the error and carries on
  (`Topic.merge` does) still has its transaction.

Nothing here reads or writes MongoDB.
"""

from __future__ import annotations

import contextlib

import psycopg2
import psycopg2.errors
from bson import ObjectId

# ---------------------------------------------------------------------------------------------------------------------
# derived data
# ---------------------------------------------------------------------------------------------------------------------


def refresh_derived(unit, topic_ids, pools=False):
    """The topics' derived rows, rewritten now: TOPIC_STAT and, with `pools`, the library / sheets memberships."""
    ids = sorted({i for i in topic_ids if i is not None})
    if not ids:
        return
    refresh_topic_stats(unit, ids)
    if pools:
        refresh_link_pools(unit, ids)


def refresh_topic_stats(unit, topic_ids):
    """TOPIC_STAT rows of `topic_ids` rewritten from the links, by the loader's statement."""
    from text_model.migration.ref_topic_links import TOPIC_STAT_SELECT

    ids = list(topic_ids)
    if not ids:
        return
    unit.execute("DELETE FROM topic_stat WHERE topic_id = ANY(%s)", (ids,))
    unit.execute(
        "INSERT INTO topic_stat (topic_id, num_text_links, num_sheet_links) "
        + TOPIC_STAT_SELECT.format(where="WHERE t.topic_id = ANY(%s)"),
        (ids,),
    )


_POOL_CONDITIONS = {"library": "rt.sheet_id IS NULL", "sheets": "rt.sheet_id IS NOT NULL"}
_POOL_HAS = """EXISTS (SELECT 1 FROM ref_topic_link rtl JOIN resource_target rt USING (external_resource_id)
                       WHERE rtl.topic_id = t.topic_id AND {cond})"""


def refresh_link_pools(unit, topic_ids):
    """`Topic.update_after_link_change` on the text model's pool table: a topic is in `library` while it has a
    ref-topic link to text (or kept as written), in `sheets` while it has one to a sheet."""
    ids = list(topic_ids)
    for name, cond in _POOL_CONDITIONS.items():
        unit.execute("INSERT INTO django_topics_topicpool (name) VALUES (%s) ON CONFLICT (name) DO NOTHING", (name,))
        pool_id = unit.execute("SELECT id FROM django_topics_topicpool WHERE name = %s", (name,))[0][0]
        has = _POOL_HAS.format(cond=cond)
        unit.execute(
            f"""DELETE FROM django_topics_topic_pools p USING django_topics_topic t
                WHERE p.topic_id = t.topic_id AND p.topicpool_id = %s AND t.topic_id = ANY(%s) AND NOT {has}""",
            (pool_id, ids),
        )
        unit.execute(
            f"""INSERT INTO django_topics_topic_pools (topic_id, topicpool_id)
                SELECT t.topic_id, %s FROM django_topics_topic t WHERE t.topic_id = ANY(%s) AND {has}
                ON CONFLICT (topic_id, topicpool_id) DO NOTHING""",
            (pool_id, ids),
        )


def _read(conn, sql, params):
    own = conn is None
    if own:
        from text_model.repository.write_unit import connect

        conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()
    finally:
        if own:
            conn.close()


def check_link_pools(conn=None, topic_ids=None) -> list[tuple]:
    """The (topic_id, pool name, stored, derived) of every library / sheets membership that differs from its
    derivation (`refresh_link_pools`). Read-only."""
    where, ids = ("AND t.topic_id = ANY(%(ids)s)", list(topic_ids)) if topic_ids is not None else ("", None)
    out = []
    for name, cond in _POOL_CONDITIONS.items():
        rows = _read(
            conn,
            f"""SELECT t.topic_id, m.stored, {_POOL_HAS.format(cond=cond)} AS derived
                FROM django_topics_topic t
                CROSS JOIN LATERAL (SELECT EXISTS (
                    SELECT 1 FROM django_topics_topic_pools p JOIN django_topics_topicpool tp ON tp.id = p.topicpool_id
                    WHERE p.topic_id = t.topic_id AND tp.name = %(name)s) AS stored) m
                WHERE m.stored IS DISTINCT FROM {_POOL_HAS.format(cond=cond)} {where}""",
            {"name": name, "ids": ids},
        )
        out += [(tid, name, stored, derived) for tid, stored, derived in rows]
    return out


def check_topic_stats(conn=None, topic_ids=None) -> list[tuple]:
    """The topics whose stored TOPIC_STAT row differs from its derivation: [(topic_id, stored, derived)] (a missing
    row is stored None). Read-only."""
    from text_model.migration.ref_topic_links import TOPIC_STAT_SELECT

    where, params = ("WHERE t.topic_id = ANY(%s)", (list(topic_ids),)) if topic_ids is not None else ("", ())
    rows = _read(
        conn,
        f"""WITH d (topic_id, n_text, n_sheet) AS ({TOPIC_STAT_SELECT.format(where=where)})
            SELECT d.topic_id, s.topic_id, s.num_text_links, s.num_sheet_links, d.n_text, d.n_sheet
            FROM d LEFT JOIN topic_stat s USING (topic_id)
            WHERE s.topic_id IS NULL OR s.num_text_links IS DISTINCT FROM d.n_text
               OR s.num_sheet_links IS DISTINCT FROM d.n_sheet""",
        params,
    )
    return [(r[0], None if r[1] is None else (r[2], r[3]), (r[4], r[5])) for r in rows]


@contextlib.contextmanager
def _savepoint(unit, name: str, duplicate: str):
    """The statements of one save: undone together when one fails, so the unit stays usable for a caller that
    catches the error. A unique violation is the save's `DuplicateRecordError(duplicate)`."""
    from sefaria.system.exceptions import DuplicateRecordError

    unit.execute(f"SAVEPOINT {name}")
    try:
        yield
    except psycopg2.errors.UniqueViolation as exc:
        unit.execute(f"ROLLBACK TO SAVEPOINT {name}")
        raise DuplicateRecordError(duplicate) from exc
    except BaseException:
        with contextlib.suppress(psycopg2.Error):  # the unit's own rollback follows
            unit.execute(f"ROLLBACK TO SAVEPOINT {name}")
        raise
    unit.execute(f"RELEASE SAVEPOINT {name}")


def _forward(unit, problems):
    """Problems a topics-loader mapper collected (`topics.Problems`), recorded as the unit's."""
    from text_model.migration.topics import ERROR_CODES

    for _domain, entity, key, code, detail in problems.rows:
        unit.problem(code, key, detail, entity=entity, severity="error" if code in ERROR_CODES else "warning")


def _topic_ids(unit, slugs):
    """The loaders' TopicIdMap for `slugs`, without the `_old_slug` fallback (see the module docstring)."""
    from text_model.migration.topics import TopicIdMap

    idmap = TopicIdMap()
    idmap.slug_to_id.update(_slug_ids(unit, "django_topics_topic", "topic_id", slugs))
    return idmap


def _slug_ids(unit, table, column, slugs) -> dict:
    slugs = sorted({s for s in slugs if isinstance(s, str)})
    if not slugs:
        return {}
    return dict(unit.execute(f"SELECT slug, {column} FROM {table} WHERE slug = ANY(%s)", (slugs,)) or [])


# ---------------------------------------------------------------------------------------------------------------------
# topics
# ---------------------------------------------------------------------------------------------------------------------


def _parasha_anchor(unit, ctx, slug, ref):
    """The anchor of a parasha topic's `ref` ({en, he, url}), by the rule of `ref_topic_links.load_parasha_anchors`,
    or None (recorded)."""
    from text_model.migration.resource_lib import reason_code, target_of
    from text_model.repository.write_links import _anchor_id
    from text_model.repository.write_text import WriteRefResolver

    if ref is None:
        return None
    if not isinstance(ref, dict) or not isinstance(ref.get("en"), str):
        unit.problem("unexpected_type", slug, {"field": "ref", "value": repr(ref)[:120]}, entity="topic")
        return None
    resolved = WriteRefResolver(ctx).resolve(ref["en"])
    target = target_of(resolved)
    if target[0] == "chunk":
        unit.problem("parasha_ref_is_single_segment", slug, {"ref": ref["en"]}, entity="topic")
        return None
    if target[0] != "anchor":
        code = reason_code(target[1]) if target[0] == "unresolved" else target[0]
        unit.problem(f"parasha_ref_{code}", slug, {"ref": ref["en"]}, entity="topic")
        return None
    return _anchor_id(unit, ctx, resolved)


def save_topic(topic, is_new: bool) -> int:
    """`Topic.save` on Postgres: TOPIC and its titles, alternative ids, person row and parasha anchor, by the topics
    loader's `map_topic`. Returns the topic id."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import topics as loader
    from text_model.repository.write_loader import DocMongo, WriteContext
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in topic._saveable_attrs().items() if k != "_id"}
    problems = loader.Problems()
    mapped = loader.map_topic(doc, problems)
    if mapped is None:
        raise InputError(f"A topic with the slug {doc.get('slug')!r} cannot be stored")
    row = mapped["topic"]
    slug = row["slug"]
    values = [loader._json(row[c]) if c in loader.JSON_TOPIC_COLUMNS else row[c] for c in loader.TOPIC_COLUMNS]
    with write_unit(f"topic:{slug}") as unit:
        unit.lock_name("topic", slug)
        with _savepoint(unit, "topic_write", f"A topic with the slug {slug!r} already exists"):
            if is_new:
                topic_id = unit.execute(
                    f"INSERT INTO django_topics_topic ({', '.join(loader.TOPIC_COLUMNS)}) "
                    f"VALUES ({', '.join(['%s'] * len(values))}) RETURNING topic_id",
                    values,
                )[0][0]
            else:
                topic_id = int(topic._id)
                found = unit.execute(
                    f"UPDATE django_topics_topic SET {', '.join(f'{c} = %s' for c in loader.TOPIC_COLUMNS)} "
                    "WHERE topic_id = %s RETURNING topic_id",
                    (*values, topic_id),
                )
                if not found:
                    msg = f"Topic inserted when expecting an update: no topic {topic_id}"
                    raise InputError(msg)
                for table in ("topic_title", "topic_alt_id", "person_topic"):
                    unit.execute(f"DELETE FROM {table} WHERE topic_id = %s", (topic_id,))  # noqa: S608
            unit.execute_values(
                f"INSERT INTO topic_title (topic_id, {', '.join(loader.TITLE_COLUMNS)}) VALUES %s",
                [(topic_id, *[t[c] for c in loader.TITLE_COLUMNS]) for t in mapped["titles"]],
            )
            unit.execute_values(
                "INSERT INTO topic_alt_id (topic_id, scheme, value) VALUES %s",
                [(topic_id, a["scheme"], a["value"]) for a in mapped["alt_ids"]],
            )
            person = mapped["person"]
            if person is not None:
                unit.execute(
                    f"INSERT INTO person_topic (topic_id, {', '.join(loader.PERSON_COLUMNS)}) "
                    f"VALUES (%s, {', '.join(['%s'] * len(loader.PERSON_COLUMNS))})",
                    (topic_id, *[loader._json(person[c]) if c == "property_sources" else person[c]
                                 for c in loader.PERSON_COLUMNS]),
                )  # fmt: skip
            ctx = WriteContext(unit, DocMongo(), [], domain="topics")
            anchor_id = _parasha_anchor(unit, ctx, slug, doc.get("ref"))
            unit.execute(
                "UPDATE django_topics_topic SET parasha_anchor_id = %s WHERE topic_id = %s "
                "AND parasha_anchor_id IS DISTINCT FROM %s",
                (anchor_id, topic_id, anchor_id),
            )
            if is_new:
                refresh_topic_stats(unit, [topic_id])  # every topic has its counters (0 and 0 without links)
        _forward(unit, problems)
        unit.stat("topics_written")
    return topic_id


def delete_topic(topic_id) -> None:
    """`Topic.delete` on Postgres (after the delete notification, whose cascade deletes the topic's links through the
    model): the topic and every row that names it (see the module docstring)."""
    from text_model.migration.ref_topic_links import delete_links
    from text_model.repository.write_unit import write_unit

    topic_id = int(topic_id)
    with write_unit(f"topic-delete:{topic_id}") as unit:
        rids = [r[0] for r in unit.execute(
            "SELECT external_resource_id FROM ref_topic_link WHERE topic_id = %s", (topic_id,))]  # fmt: skip
        if rids:
            with unit.conn.cursor() as cur:
                delete_links(cur, rids)
            unit.stat("ref_topic_links_deleted", len(rids))
        unit.execute("UPDATE ref_topic_link SET unambiguous_topic_id = NULL WHERE unambiguous_topic_id = %s",
                     (topic_id,))  # fmt: skip
        unit.execute("UPDATE topic_link SET from_topic_id = NULL WHERE from_topic_id = %s", (topic_id,))
        unit.execute("UPDATE topic_link SET to_topic_id = NULL WHERE to_topic_id = %s", (topic_id,))
        unit.execute("DELETE FROM django_topics_seasonaltopic WHERE topic_id = %s OR secondary_topic_id = %s",
                     (topic_id, topic_id))  # fmt: skip
        for table in (
            "django_topics_topicoftheday",
            "django_topics_topic_pools",
            "work_author",
            "topic_title",
            "topic_alt_id",
            "person_topic",
            "topic_stat",
            "django_topics_topic",
        ):
            unit.execute(f"DELETE FROM {table} WHERE topic_id = %s", (topic_id,))  # noqa: S608
        unit.stat("topics_deleted")


def repoint_work_authors(from_slug: str, to_slug: str) -> int:
    """`Topic.merge`'s rewrite of `index.authors` on Postgres: the works of `from_slug` are by `to_slug` (WORK_AUTHOR
    rows repointed in place, keeping their position; a work by both keeps the row it had for `to_slug`). Returns the
    number of works. After a slug change there is nothing to do: the rows point at the topic id."""
    from text_model.repository.write_unit import write_unit

    with write_unit(f"topic-merge-authors:{from_slug}") as unit:
        ids = _slug_ids(unit, "django_topics_topic", "topic_id", [from_slug, to_slug])
        old, new = ids.get(from_slug), ids.get(to_slug)
        if old is None or new is None or old == new:
            return 0
        unit.execute(
            "DELETE FROM work_author a WHERE a.topic_id = %s AND EXISTS "
            "(SELECT 1 FROM work_author b WHERE b.work_id = a.work_id AND b.topic_id = %s)",
            (old, new),
        )
        rows = unit.execute("UPDATE work_author SET topic_id = %s WHERE topic_id = %s RETURNING work_id", (new, old))
        return len(rows or [])


# ---------------------------------------------------------------------------------------------------------------------
# intra-topic links
# ---------------------------------------------------------------------------------------------------------------------

_INTRA_COLUMNS = [
    "from_topic_id", "to_topic_id", "topic_link_type_id", "topic_data_source_id", "generated_by",
    "is_judgement_call", "ranking_scores",
]  # fmt: skip


def save_intra_link(link, is_new: bool) -> int:
    """`IntraTopicLink.save` on Postgres: one TOPIC_LINK row by the topics loader's `map_topic_link`."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import topics as loader
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in link._saveable_attrs().items() if k != "_id"}
    doc["_id"] = "new" if is_new else link._id
    with write_unit(f"intra-topic-link:{doc.get('fromTopic')}:{doc.get('toTopic')}") as unit:
        problems = loader.Problems()
        row = loader.map_topic_link(
            doc,
            _topic_ids(unit, [doc.get("fromTopic"), doc.get("toTopic")]),
            _slug_ids(unit, "topic_link_type", "topic_link_type_id", [doc.get("linkType")]),
            _slug_ids(unit, "topic_data_source", "topic_data_source_id", [doc.get("dataSource")]),
            problems,
        )
        if row is None:
            raise InputError(f"An intra-topic link of type {doc.get('linkType')!r} cannot be stored")
        values = [loader._json(row[c]) if c == "ranking_scores" else row[c] for c in _INTRA_COLUMNS]
        with _savepoint(unit, "intra_topic_link_write", "The intra-topic link already exists"):
            if is_new:
                link_id = unit.execute(
                    f"INSERT INTO topic_link ({', '.join(_INTRA_COLUMNS)}) "
                    f"VALUES ({', '.join(['%s'] * len(values))}) RETURNING topic_link_id",
                    values,
                )[0][0]
            else:
                link_id = int(link._id)
                if not unit.execute(
                    f"UPDATE topic_link SET {', '.join(f'{c} = %s' for c in _INTRA_COLUMNS)} "
                    "WHERE topic_link_id = %s RETURNING topic_link_id",
                    (*values, link_id),
                ):
                    msg = f"IntraTopicLink inserted when expecting an update: no topic link {link_id}"
                    raise InputError(msg)
        _forward(unit, problems)
        unit.stat("intra_topic_links_written")
    return link_id


def delete_intra_link(link_id) -> None:
    from text_model.repository.write_unit import write_unit

    with write_unit("intra-topic-link-delete") as unit:
        unit.execute("DELETE FROM topic_link WHERE topic_link_id = %s", (int(link_id),))
        unit.stat("intra_topic_links_deleted")


# ---------------------------------------------------------------------------------------------------------------------
# ref-topic links
# ---------------------------------------------------------------------------------------------------------------------


class _Lookups:
    """`ref_topic_links.Lookups` for one link, read from Postgres (the edition of its charLevelData by version title
    and language, as `write_links._Editions` finds a version's edition)."""

    def __init__(self, unit, topic_ids, link_types, data_sources):
        self.topics = topic_ids
        self.link_types = link_types
        self.data_sources = data_sources
        self.editions: dict = {}
        self.unit = unit

    def topic(self, slug):
        return self.topics.resolve(slug)

    def add_edition(self, work_id, version_title, language):
        from text_model.repository.write_links import _Editions

        edition = _Editions(self.unit).for_version(work_id, version_title, language)
        if edition is not None:
            self.editions[(work_id, version_title, language)] = edition


def _target(unit, ctx, tref):
    """(Target, anchor ids) of a ref-topic link's ref: the loader's `target_of` with the write path's resolver; a
    single segment without text gets a chunk placed there (as a link end does)."""
    from text_model.migration.resource_lib import target_of
    from text_model.repository.write_links import _anchor_id, _segment_without_text
    from text_model.repository.write_text import WriteRefResolver

    resolved = WriteRefResolver(ctx).resolve(tref)
    if resolved.reason == "segment_has_no_text":
        resolved = _segment_without_text(unit, ctx, resolved)
    target = target_of(resolved)
    anchors = {}
    if target[0] == "anchor":
        anchors[target[1]] = _anchor_id(unit, ctx, resolved)
    return target, anchors


def save_ref_link(link, is_new: bool, derived: bool = True) -> ObjectId:
    """`RefTopicLink.save` on Postgres: EXTERNAL_RESOURCE, REF_TOPIC_LINK, its RESOURCE_TARGET and descriptions, as
    `ref_topic_links.load_link_batch` writes one loaded link; then the derived rows of its topic (and of the topic it
    left). Returns the link's id (its `public_id` as ObjectId). `derived=False`: a bulk writer refreshes the derived
    rows of every topic itself, once, in the same unit (`replace_secondary_topic_data`)."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import ref_topic_links as loader
    from text_model.migration.resource_lib import TARGET_COLUMNS, Flagger, reason_code, sheet_too_large, target_row
    from text_model.migration.resources import _bool, _str
    from text_model.migration.topics import _json
    from text_model.repository.write_loader import DocMongo, WriteContext
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in link._saveable_attrs().items() if k != "_id"}
    key = str(ObjectId()) if is_new else str(link._id)
    E = "ref_topic_link"
    with write_unit(f"ref-topic-link:{doc.get('toTopic')}") as unit:
        ctx = WriteContext(unit, DocMongo(), [], domain="topics")
        P = Flagger(ctx)
        with _savepoint(unit, "ref_topic_link_write", f"Ref-topic link {key} already exists"):
            P.check_fields(doc, loader.LINK_FIELDS, E, key)
            lookups = _Lookups(
                unit,
                _topic_ids(unit, [doc.get("toTopic"), doc.get("unambiguousToTopic")]),
                _slug_ids(unit, "topic_link_type", "topic_link_type_id", [doc.get("linkType")]),
                _slug_ids(unit, "topic_data_source", "topic_data_source_id", [doc.get("dataSource")]),
            )
            slug = doc.get("toTopic")
            tid, _how = lookups.topic(slug) if isinstance(slug, str) else (None, "invalid")
            if tid is None:
                raise InputError(f"A ref-topic link to {slug!r}, which is no topic, cannot be stored")
            ltid = lookups.link_types.get(doc.get("linkType"))
            if ltid is None:
                raise InputError(f"A ref-topic link of type {doc.get('linkType')!r} cannot be stored")
            ds = doc.get("dataSource")
            dsid = lookups.data_sources.get(ds) if isinstance(ds, str) else None
            if dsid is None:
                P("ref_topic_link_unknown_data_source", key, {"dataSource": repr(ds)[:60]}, entity=E,
                  severity="warning")  # fmt: skip
            uslug, uid = doc.get("unambiguousToTopic"), None
            if uslug is not None:
                uid, uhow = lookups.topic(uslug) if isinstance(uslug, str) else (None, "invalid")
                if uid is None:
                    P("ref_topic_link_unambiguous_topic_missing", key,
                      {"unambiguousToTopic": repr(uslug)[:100], "how": uhow}, entity=E, severity="warning")  # fmt: skip
            ref = doc.get("ref")
            row = {
                "public_id": key,
                "generated_by": _str(P, E, key, "generatedBy", doc.get("generatedBy")),
                "is_judgement_call": _bool(P, E, key, "isJudgementCall", doc.get("isJudgementCall")),
                "topic_id": tid,
                "topic_data_source_id": dsid,
                "topic_link_type_id": ltid,
                "unambiguous_topic_id": uid,
                **loader.split_order(doc.get("order"), P, key),
            }
            target, anchor_ids = _target(unit, ctx, ref)
            cld, extra = doc.get("charLevelData"), None
            if cld is not None:
                if isinstance(cld, dict) and target[0] in ("chunk", "anchor", "unresolved"):
                    lookups.add_edition(target[-1], cld.get("versionTitle"), cld.get("language"))
                pending = []
                extra = loader.convert_char_level(P, key, cld, target, lookups, {}, pending)
                if extra is not None:
                    loader.finish_char_level(P, key, extra, target, loader.StringSource(ctx).fetch(set(pending)), ctx)
            row["original_start_char"], row["original_end_char"] = loader.original_offsets(cld, extra)
            row["ranking_scores"] = _json(row["ranking_scores"])
            link_columns = loader.LINK_COLUMNS[1:]
            old_topic = None
            if is_new:
                rid = ctx.ids.allocate("external_resource", 1)[0]
                unit.execute(
                    "INSERT INTO external_resource (external_resource_id, kind) VALUES (%s, 'ref_topic_link')", (rid,)
                )
                unit.execute(
                    f"INSERT INTO ref_topic_link (external_resource_id, {', '.join(link_columns)}) "
                    f"VALUES (%s, {', '.join(['%s'] * len(link_columns))})",
                    (rid, *[row[c] for c in link_columns]),
                )
            else:
                found = unit.execute(
                    "SELECT external_resource_id, topic_id FROM ref_topic_link WHERE public_id = %s", (key,)
                )
                if not found:
                    msg = f"RefTopicLink inserted when expecting an update: no ref-topic link {key}"
                    raise InputError(msg)
                rid, old_topic = found[0]
                unit.execute(
                    f"UPDATE ref_topic_link SET {', '.join(f'{c} = %s' for c in link_columns)} "
                    "WHERE external_resource_id = %s",
                    (*[row[c] for c in link_columns], rid),
                )
                unit.execute("DELETE FROM resource_target WHERE external_resource_id = %s", (rid,))
                unit.execute("DELETE FROM ref_topic_link_description WHERE external_resource_id = %s", (rid,))
            if target[0] == "unresolved":
                P(f"ref_topic_link_ref_{reason_code(target[1])}", key, {"ref": ref, "reason": target[1]}, entity=E,
                  severity="warning")  # fmt: skip
            elif sheet_too_large(target):
                P("ref_topic_link_sheet_id_out_of_range", key, {"ref": ref}, entity=E)
            target_extra = {k: v for k, v in (extra or {}).items() if not k.startswith("_")}
            unit.copy(
                "resource_target",
                TARGET_COLUMNS,
                [target_row(rid, "ref_topic_link", 0, target, anchor_ids, ref, **target_extra)],
            )
            if target_extra.get("start_offset") is not None:
                # char offsets as served, derived data stored with the target (served_offsets.py, Decided 65)
                from text_model.repository import served_offsets

                served_offsets.refresh(unit, resource_ids=[rid])
            descriptions = doc.get("descriptions")
            if descriptions is not None:
                if not isinstance(descriptions, dict):
                    P.unexpected_type(E, key, "descriptions", descriptions, "dict")
                else:
                    rows = []
                    for lang, d in descriptions.items():
                        m = loader.map_description(lang, d, P, key)
                        if m is not None:
                            rows.append((rid, *[m[c] for c in loader.DESCRIPTION_COLUMNS[1:]]))
                    unit.copy("ref_topic_link_description", loader.DESCRIPTION_COLUMNS, rows)
            if derived:
                refresh_derived(unit, [tid, old_topic], pools=True)
        unit.stat("ref_topic_links_written")
    return ObjectId(key)


def delete_ref_link(public_id) -> None:
    """`RefTopicLink.delete` on Postgres: the link, its target and descriptions (anchors stay: other rows share them),
    then the derived rows of its topic."""
    from text_model.migration.ref_topic_links import delete_links
    from text_model.repository.write_unit import write_unit

    with write_unit("ref-topic-link-delete") as unit:
        found = unit.execute(
            "SELECT external_resource_id, topic_id FROM ref_topic_link WHERE public_id = %s", (str(public_id),)
        )
        if not found:
            return
        rid, tid = found[0]
        with unit.conn.cursor() as cur:
            delete_links(cur, [rid])
        refresh_derived(unit, [tid], pools=True)
        unit.stat("ref_topic_links_deleted")


# A target kept as written (`unresolved_ref`) lies in the work whose title its ref starts with, as MongoDB's
# cascades match a link's `ref` (Ref.regex: the title, then the end, a space or a comma).
_WRITTEN_IN_TITLE = """rt.unresolved_ref IS NOT NULL AND left(rt.unresolved_ref, %(n)s) = %(title)s
    AND (length(rt.unresolved_ref) = %(n)s OR substr(rt.unresolved_ref, %(n)s + 1, 1) IN (' ', ','))"""


def ref_link_ids_of_work(title: str) -> list[ObjectId]:
    """The ids of the ref-topic links whose target lies in the work `title`: a chunk of the work, an anchor in one of
    its structures, or a ref of the work kept as written. By the rows, not by the text: when an index is deleted its
    versions go first, and a ref without text finds nothing through `Ref.topiclinkset`."""
    from text_model.repository import library_docs

    rows = library_docs.Reader().fetch(
        f"""SELECT l.public_id FROM ref_topic_link l WHERE l.external_resource_id IN (
                SELECT rt.external_resource_id FROM resource_target rt JOIN chunk c USING (chunk_id)
                JOIN work w USING (work_id) WHERE w.title = %(title)s AND rt.resource_kind = %(kind)s
              UNION
                SELECT rt.external_resource_id FROM resource_target rt JOIN anchor a USING (anchor_id)
                JOIN structure s USING (structure_id) JOIN work w USING (work_id) WHERE w.title = %(title)s AND rt.resource_kind = %(kind)s
              UNION
                SELECT rt.external_resource_id FROM resource_target rt
                WHERE rt.resource_kind = %(kind)s AND {_WRITTEN_IN_TITLE})
            ORDER BY l.public_id""",
        {"title": title, "n": len(title), "kind": "ref_topic_link"},
    )
    return [ObjectId(r[0]) for r in rows]


def delete_ref_links_into(unit, chunk_ids, anchor_ids, title=None) -> int:
    """The ref-topic links whose target lies in a deleted work (its chunks and anchors and, with `title`, the refs
    of the work kept as written): deleted with it, in the work's unit, as MongoDB's
    `process_index_delete_in_topic_links` deletes them. Their topics' stats and pools follow."""
    from text_model.migration.ref_topic_links import delete_links

    written = f"OR ({_WRITTEN_IN_TITLE})" if title is not None else ""
    rows = unit.execute(
        f"""SELECT DISTINCT l.external_resource_id, l.topic_id FROM ref_topic_link l
            JOIN resource_target rt USING (external_resource_id)
            WHERE rt.resource_kind = 'ref_topic_link'
              AND (rt.chunk_id = ANY(%(c)s) OR rt.anchor_id = ANY(%(a)s) {written})""",
        {"c": list(chunk_ids), "a": list(anchor_ids), "title": title, "n": len(title or "")},
    )
    if not rows:
        return 0
    with unit.conn.cursor() as cur:
        delete_links(cur, [r[0] for r in rows])
    refresh_derived(unit, [r[1] for r in rows], pools=True)
    unit.stat("ref_topic_links_deleted", len(rows))
    return len(rows)


def rename_unresolved_refs(old_title: str, new_title: str) -> int:
    """An index rename on Postgres: the ref-topic link targets kept as written (no text) whose ref starts with the
    old title are rewritten, as MongoDB rewrites every link's `ref` (`process_index_title_change_in_topic_links`);
    the other targets point at chunks and anchors and follow by key."""
    from text_model.repository.write_unit import write_unit

    with write_unit(f"topic-links-rename:{old_title}") as unit:
        rows = unit.execute(
            f"""UPDATE resource_target rt SET unresolved_ref = %(new)s || substr(rt.unresolved_ref, %(n)s + 1)
                WHERE rt.resource_kind = 'ref_topic_link' AND {_WRITTEN_IN_TITLE}
                RETURNING rt.resource_target_id""",
            {"new": new_title, "title": old_title, "n": len(old_title)},
        )
        return len(rows or [])


# ---------------------------------------------------------------------------------------------------------------------
# bulk writes: the batch jobs and `Set.delete(bulk_delete=True)` (complete-model.md Decided 64)
# ---------------------------------------------------------------------------------------------------------------------


def refresh_all_derived(pools: bool = True) -> int:
    """TOPIC_STAT of every topic rewritten from the links and, with `pools`, the `library` / `sheets` memberships: the
    whole of `add_num_sources_to_topics` on Postgres, and the last step of every bulk write of ref-topic links.
    Returns the number of topics."""
    from text_model.repository.write_unit import write_unit

    with write_unit("topics-derived-refresh") as unit:
        ids = [r[0] for r in unit.execute("SELECT topic_id FROM django_topics_topic ORDER BY topic_id")]
        refresh_derived(unit, ids, pools=pools)
        unit.stat("topics_derived_refreshed", len(ids))
    return len(ids)


def delete_links_bulk(intra_ids=(), ref_public_ids=()) -> tuple[int, int]:
    """`IntraTopicLinkSet.delete(bulk_delete=True)` / `RefTopicLinkSet.delete(bulk_delete=True)` and the jobs that
    delete links by a query without loading them (`update_authors_data`): the rows, in one unit, without the model's
    notifications (as MongoDB's `delete_many` runs none). The derived rows of the ref-topic links' topics are
    rewritten in the same unit (MongoDB leaves `numSources` and the pools as they were). Returns the numbers of
    intra-topic and ref-topic links deleted."""
    from text_model.migration.ref_topic_links import delete_links
    from text_model.repository.write_unit import write_unit

    intra_ids = [int(i) for i in intra_ids]
    ref_public_ids = [str(i) for i in ref_public_ids]
    with write_unit("topic-links-bulk-delete") as unit:
        intra = unit.execute("DELETE FROM topic_link WHERE topic_link_id = ANY(%s) RETURNING topic_link_id",
                             (intra_ids,)) if intra_ids else []  # fmt: skip
        rows = unit.execute("SELECT external_resource_id, topic_id FROM ref_topic_link WHERE public_id = ANY(%s)",
                            (ref_public_ids,)) if ref_public_ids else []  # fmt: skip
        if rows:
            with unit.conn.cursor() as cur:
                delete_links(cur, [r[0] for r in rows])
            refresh_derived(unit, [r[1] for r in rows], pools=True)
        unit.stat("intra_topic_links_deleted", len(intra or []))
        unit.stat("ref_topic_links_deleted", len(rows))
    return len(intra or []), len(rows)


def delete_topics_bulk(topic_ids) -> int:
    """`TopicSet.delete(bulk_delete=True)`: the topics and every row that names them (`delete_topic`), in one unit,
    without the delete notification's cascade (MongoDB's `delete_many` leaves the links naming the missing topics;
    here a ref-topic link cannot outlive its topic and intra-topic link ends become null, Decided 62)."""
    from text_model.repository.write_unit import write_unit

    ids = [int(i) for i in topic_ids]
    with write_unit("topics-bulk-delete"):
        for tid in ids:
            delete_topic(tid)
    return len(ids)


_ORDER_COLUMNS = ["curated_rank_en", "curated_rank_he", "editorial_position", "user_votes", "ranking_scores"]


def replace_secondary_topic_data(links) -> dict:
    """The storage step of `recalculate_secondary_topic_data` (MongoDB: every sheet link deleted through the model,
    then one `bulk_write` of `$set: {order}` for the links that have an id and inserts for those that do not), in one
    unit of work:

    * every ref-topic link to a sheet is deleted (the job regenerates them from the sheets);
    * `order` of each link that has an id is rewritten: an intra-topic link's `ranking_scores`, a ref-topic link's
      editorial columns and `ranking_scores` by the loader's `split_order`;
    * each link without an id is inserted as its `save` would write it (`save_ref_link` / `save_intra_link`: a saved
      row equals a loaded row), without the model's validation, as MongoDB's `InsertOne`. A link Postgres cannot hold
      (its topic or link type does not exist) is skipped and recorded (`bulk_link_not_stored`, domain `write`);
      MongoDB inserts it dangling;
    * TOPIC_STAT and the `library` / `sheets` pools of every topic are rewritten from the links (MongoDB's deletes
      recount each topic and its bulk insert does not, which leaves `numSourceSheets` at 0 until the next link save).

    `links`: `IntraTopicLink` and `RefTopicLink` objects. Returns the counts."""
    from sefaria.system.exceptions import DuplicateRecordError, InputError
    from text_model.migration import ref_topic_links as loader
    from text_model.migration.ref_topic_links import delete_links
    from text_model.migration.resource_lib import Flagger
    from text_model.migration.topics import _json
    from text_model.repository.write_loader import DocMongo, WriteContext
    from text_model.repository.write_unit import write_unit

    out = {"sheet_links_deleted": 0, "ref_orders_updated": 0, "intra_orders_updated": 0, "links_inserted": 0,
           "links_skipped": 0}  # fmt: skip
    with write_unit("secondary-topic-data") as unit:
        P = Flagger(WriteContext(unit, DocMongo(), [], domain="topics"))
        rids = [r[0] for r in unit.execute(
            "SELECT DISTINCT l.external_resource_id FROM ref_topic_link l JOIN resource_target rt "
            "USING (external_resource_id) WHERE rt.sheet_id IS NOT NULL")]  # fmt: skip
        with unit.conn.cursor() as cur:
            delete_links(cur, rids)
        out["sheet_links_deleted"] = len(rids)
        intra_rows, ref_rows, new_links = [], [], []
        for link in links:
            is_intra = getattr(link, "class", None) == "intraTopic" or hasattr(link, "fromTopic")
            link_id = getattr(link, "_id", None)
            if not link_id:
                new_links.append((link, is_intra))
            elif is_intra:
                intra_rows.append((int(link_id), _json(getattr(link, "order", None))))
            else:
                split = loader.split_order(getattr(link, "order", None), P, str(link_id))
                split["ranking_scores"] = _json(split["ranking_scores"])
                ref_rows.append((str(link_id), *[split[c] for c in _ORDER_COLUMNS]))
        if intra_rows:
            found = unit.execute_values(
                "UPDATE topic_link l SET ranking_scores = v.scores::jsonb FROM (VALUES %s) AS v(id, scores) "
                "WHERE l.topic_link_id = v.id::integer RETURNING l.topic_link_id",
                intra_rows,
                fetch=True,
            )
            out["intra_orders_updated"] = len(found)
        if ref_rows:
            found = unit.execute_values(
                "UPDATE ref_topic_link l SET curated_rank_en = v.a::integer, curated_rank_he = v.b::integer, "
                "editorial_position = v.c::numeric, user_votes = v.d::numeric, ranking_scores = v.e::jsonb "
                "FROM (VALUES %s) AS v(pid, a, b, c, d, e) WHERE l.public_id = v.pid RETURNING l.external_resource_id",
                ref_rows,
                fetch=True,
            )
            out["ref_orders_updated"] = len(found)
        for link, is_intra in new_links:
            try:
                if is_intra:
                    save_intra_link(link, True)
                else:
                    save_ref_link(link, True, derived=False)
                out["links_inserted"] += 1
            except (InputError, DuplicateRecordError) as exc:
                out["links_skipped"] += 1
                unit.problem("bulk_link_not_stored", getattr(link, "toTopic", None),
                             {"ref": getattr(link, "ref", None), "fromTopic": getattr(link, "fromTopic", None),
                              "linkType": getattr(link, "linkType", None), "reason": str(exc)[:300]},
                             entity="topic_link" if is_intra else "ref_topic_link")  # fmt: skip
        ids = [r[0] for r in unit.execute("SELECT topic_id FROM django_topics_topic ORDER BY topic_id")]
        refresh_derived(unit, ids, pools=True)
        for name, n in out.items():
            unit.stat(name, n)
    return out


def set_description_if_unchanged(public_id, lang: str, original, new) -> bool:
    """The compare-and-set of one language's description of a ref-topic link (the topic-prompt editor: MongoDB's
    `update_one({_id, descriptions.<lang>: original}, {$set: ...})`): the link's row is locked, the stored
    description is compared with `original` as the read face serves it, and `new` is written by the loader's
    `map_description` only when they are equal. Returns whether it was written (False: the link is gone or somebody
    changed the description in between)."""
    from text_model.migration import ref_topic_links as loader
    from text_model.migration.resource_lib import Flagger
    from text_model.repository.write_loader import DocMongo, WriteContext
    from text_model.repository.write_unit import write_unit

    with write_unit("ref-topic-link-description") as unit:
        found = unit.execute(
            "SELECT external_resource_id FROM ref_topic_link WHERE public_id = %s FOR UPDATE", (str(public_id),)
        )
        if not found:
            return False
        rid = found[0][0]
        rows = unit.execute(
            f"SELECT {', '.join(loader.DESCRIPTION_COLUMNS[2:])} FROM ref_topic_link_description "  # noqa: S608
            "WHERE external_resource_id = %s AND language = %s",
            (rid, lang),
        )
        if not rows:
            return False  # MongoDB's filter matches no link without that language's description
        stored = {
            key: value
            for key, value in zip(("title", "prompt", "ai_title", "ai_prompt", "ai_context", "published",
                                   "review_state"), rows[0])
            if value is not None
        }  # fmt: skip
        if stored != original:
            return False
        P = Flagger(WriteContext(unit, DocMongo(), [], domain="topics"))
        mapped = loader.map_description(lang, new, P, str(public_id))
        if mapped is None:
            return False
        columns = loader.DESCRIPTION_COLUMNS[2:]
        unit.execute(
            f"UPDATE ref_topic_link_description SET {', '.join(f'{c} = %s' for c in columns)} "  # noqa: S608
            "WHERE external_resource_id = %s AND language = %s",
            (*[mapped[c] for c in columns], rid, lang),
        )
        unit.stat("ref_topic_link_descriptions_written")
    return True


# ---------------------------------------------------------------------------------------------------------------------
# link types and data sources
# ---------------------------------------------------------------------------------------------------------------------


def save_link_type(link_type, is_new: bool) -> int:
    """`TopicLinkType.save` on Postgres: one TOPIC_LINK_TYPE row by the topics loader's `map_link_type` (the scope as
    {from: [slug], to: [slug]}, as `load_link_types` builds it)."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import topics as loader
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in link_type._saveable_attrs().items() if k != "_id"}
    problems = loader.Problems()
    mapped = loader.map_link_type(doc, problems)
    if mapped is None:
        raise InputError("A topic link type needs a slug and an inverse slug")
    row, scope = mapped
    value = {}
    for side, slug in scope:
        value.setdefault(side, []).append(slug)
    row["scope"] = value or None
    values = [loader._json(row[c]) if c in ("alt_ids", "scope") else row[c] for c in loader.LINK_TYPE_COLUMNS]
    with write_unit(f"topic-link-type:{row['slug']}") as unit:
        with _savepoint(
            unit, "link_type_write", f"A topic link type {row['slug']!r} / {row['inverse_slug']!r} already exists"
        ):
            if is_new:
                type_id = unit.execute(
                    f"INSERT INTO topic_link_type ({', '.join(loader.LINK_TYPE_COLUMNS)}) "
                    f"VALUES ({', '.join(['%s'] * len(values))}) RETURNING topic_link_type_id",
                    values,
                )[0][0]
            else:
                type_id = int(link_type._id)
                if not unit.execute(
                    f"UPDATE topic_link_type SET {', '.join(f'{c} = %s' for c in loader.LINK_TYPE_COLUMNS)} "
                    "WHERE topic_link_type_id = %s RETURNING topic_link_type_id",
                    (*values, type_id),
                ):
                    msg = f"TopicLinkType inserted when expecting an update: no link type {type_id}"
                    raise InputError(msg)
        _forward(unit, problems)
    return type_id


def delete_link_type(type_id) -> None:
    """A link type that links use cannot be deleted (TOPIC_LINK / REF_TOPIC_LINK need one; the loader drops a link
    whose type is missing): refused with InputError. MongoDB deletes it and leaves the links naming it."""
    from sefaria.system.exceptions import InputError
    from text_model.repository.write_unit import write_unit

    with write_unit("topic-link-type-delete") as unit:
        used = unit.execute(
            "SELECT (SELECT count(*) FROM topic_link WHERE topic_link_type_id = %(t)s) + "
            "(SELECT count(*) FROM ref_topic_link WHERE topic_link_type_id = %(t)s)",
            {"t": int(type_id)},
        )[0][0]
        if used:
            msg = f"Topic link type {type_id} is used by {used} link(s) and cannot be deleted"
            raise InputError(msg)
        unit.execute("DELETE FROM topic_link_type WHERE topic_link_type_id = %s", (int(type_id),))


_DATA_SOURCE_COLUMNS = ["slug", "display_name_en", "display_name_he", "url", "description"]


def save_data_source(data_source, is_new: bool) -> int:
    """`TopicDataSource.save` on Postgres: one TOPIC_DATA_SOURCE row by the topics loader's `map_data_source`."""
    from sefaria.system.exceptions import InputError
    from text_model.migration import topics as loader
    from text_model.repository.write_unit import write_unit

    doc = {k: v for k, v in data_source._saveable_attrs().items() if k != "_id"}
    problems = loader.Problems()
    row = loader.map_data_source(doc, problems)
    if row is None:
        raise InputError("A topic data source needs a slug")
    cols = _DATA_SOURCE_COLUMNS
    with write_unit(f"topic-data-source:{row['slug']}") as unit:
        with _savepoint(unit, "data_source_write", f"A topic data source {row['slug']!r} already exists"):
            if is_new:
                source_id = unit.execute(
                    f"INSERT INTO topic_data_source ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) "
                    "RETURNING topic_data_source_id",
                    [row[c] for c in cols],
                )[0][0]
            else:
                source_id = int(data_source._id)
                if not unit.execute(
                    f"UPDATE topic_data_source SET {', '.join(f'{c} = %s' for c in cols)} "
                    "WHERE topic_data_source_id = %s RETURNING topic_data_source_id",
                    (*[row[c] for c in cols], source_id),
                ):
                    msg = f"TopicDataSource inserted when expecting an update: no data source {source_id}"
                    raise InputError(msg)
        _forward(unit, problems)
    return source_id


def delete_data_source(source_id) -> None:
    """Links that named the data source keep no data source (null: the loader's form of a data source that is not
    there; MongoDB leaves them naming the deleted slug)."""
    from text_model.repository.write_unit import write_unit

    with write_unit("topic-data-source-delete") as unit:
        sid = int(source_id)
        unit.execute("UPDATE topic_link SET topic_data_source_id = NULL WHERE topic_data_source_id = %s", (sid,))
        unit.execute("UPDATE ref_topic_link SET topic_data_source_id = NULL WHERE topic_data_source_id = %s", (sid,))
        unit.execute("DELETE FROM topic_data_source WHERE topic_data_source_id = %s", (sid,))
