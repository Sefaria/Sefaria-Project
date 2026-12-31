"""Version (EDITION / EDITION_WORK) writes on Postgres (step 4, slice 8c; complete-model.md Decided 58).

The version -> edition write rule (the loader's identity and value rules, `text_model/migration/editions.py`, applied
to one version at a time; existing editions are never regrouped by a write):

* **Placing a version** (a new version, or one whose identity changed: versionTitle, actualLanguage, direction):
  the loader's `group_versions` is run on the (versionTitle, language) group as Postgres holds it now plus this
  version; the key it gives this version is joined when an edition with that key exists, else a new edition is
  created with it. So a named publication already in the library is joined (one edition across works), and a
  multi-work group the reviewed list does not cover is split per work (`|work=<title>`), as the loader does. Two
  further rules the loader also has: a second version of the same work under one key gets `|version=<id>`
  (`two_versions_one_edition_one_work`), and an edition whose direction differs from the version's is not joined
  (`|direction=<d>`; the loader reports `edition_direction_varies` and keeps the first).
* **Values** (the 11 EDITION / EDITION_WORK override columns): an edition that holds only this work keeps the
  version's own values on EDITION (no overrides), as the loader does for a one-work edition; in an edition shared
  with other works the version's value is compared with the edition's after the loader's noise normalisation
  (`editions.canon`), and only a different value is stored, as this work's override (`''` = an explicit "no value");
  the shared edition is never edited by one of its works.
* **Per-work settings** (isPrimary, priority, status, isSource, method, hasManuallyWrappedRefs) are EDITION_WORK
  columns.
* A version whose identity changes in a shared edition leaves it: it is placed as above and its chunk-editions and
  its text history move to the edition it now belongs to (by key; nothing else names the edition). An edition left
  with no work is deleted unless something still names it (history, link details, topic-link targets, lexicons),
  which keeps a deleted version's history readable, as MongoDB keeps it.
"""

from __future__ import annotations

from bson import ObjectId

from text_model.migration import editions as edition_rules
from text_model.migration.texts import EDITION_WORK_COLUMNS
from text_model.repository.versions import EDITION_FIELDS

IDENTITY_FIELDS = ("versionTitle", "actualLanguage", "direction", "languageFamilyName")
PER_WORK_COLUMNS = {
    "isPrimary": "is_primary_edition",
    "priority": "priority",
    "status": "is_locked",
    "isSource": "is_original_language",
    "method": "creation_method",
    "hasManuallyWrappedRefs": "has_manual_citation_links",
}
# What names an edition besides EDITION_WORK: an edition with any of these is kept when its last work goes.
EDITION_REFERENCES = [
    ("chunk_edition", "edition_id"),
    ("chunk_edition_history", "edition_id"),
    ("link_end_detail", "edition_id"),
    ("resource_target", "edition_id"),
    ("lexicon", "edition_id"),
    ("link", "found_in_edition_id"),
    ("global_notification", "edition_id"),
    ("user_history", "edition_en_id"),
    ("user_history", "edition_he_id"),
    ("user_last_place", "edition_en_id"),
    ("user_last_place", "edition_he_id"),
]


def _blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def _column_value(field, value):
    if _blank(value):
        return None
    if field == "digitizedBySefaria":
        return bool(value)
    return value


def _per_work_values(doc):
    prio = doc.get("priority")
    if prio is not None and (isinstance(prio, bool) or not isinstance(prio, (int, float))):
        try:
            prio = float(prio)
        except (TypeError, ValueError):
            prio = None
    source = doc.get("isSource")
    return {
        "is_primary_edition": bool(doc.get("isPrimary")),
        "priority": prio,
        "is_locked": doc.get("status") == "locked",
        "is_original_language": source if isinstance(source, bool) or source is None else bool(source),
        "creation_method": doc.get("method"),
        "has_manual_citation_links": doc.get("hasManuallyWrappedRefs"),
    }


def _derived_family(language, legacy):
    from sefaria.constants.model import LANGUAGE_CODES

    return LANGUAGE_CODES.get(language) or LANGUAGE_CODES.get(legacy)


def _index_doc(title):
    from sefaria.model import library

    try:
        idx = library.get_index(title)
    except Exception:  # noqa: BLE001 -- a work the library does not know groups by an empty family
        return {"title": title}
    return {"title": title, "categories": getattr(idx, "categories", []),
            "collective_title": getattr(idx, "collective_title", None)}  # fmt: skip


def place(unit, work_id, work_title, doc, public_id, exclude_edition=None):
    """(edition_key, edition_id or None) the loader's identity rules give this version now (see the module
    docstring). `exclude_edition`: the version's current edition, left out of the group (an identity change)."""
    vt, lang = doc["versionTitle"], doc.get("actualLanguage") or doc.get("language")
    members = unit.execute(
        """SELECT ew.public_id, w.title, e.edition_id, e.edition_key, e.direction,
                  coalesce(nullif(ew.origin_url, ''), e.origin_url)
           FROM edition e JOIN edition_work ew USING (edition_id) JOIN work w ON w.work_id = ew.work_id
           WHERE e.title = %s AND e.language = %s AND e.edition_id IS DISTINCT FROM %s""",
        (vt, lang, exclude_edition),
    )
    versions = [
        {"_id": pid, "title": t, "versionTitle": vt, "actualLanguage": lang, "versionSource": src}
        for pid, t, _e, _k, _d, src in members
    ]
    versions.append({"_id": public_id, "title": work_title, "versionTitle": vt, "actualLanguage": lang,
                     "versionSource": doc.get("versionSource")})  # fmt: skip
    index_docs = {v["title"]: _index_doc(v["title"]) for v in versions}
    found = edition_rules.group_versions(versions, index_docs, edition_rules.read_reviewed_groups(), None, None)
    key = next(e["key"] for e in found if any(v["_id"] == public_id for v in e["versions"]))
    unit.lock_name("edition", key)
    row = unit.execute("SELECT edition_id, direction FROM edition WHERE edition_key = %s", (key,))
    if row and row[0][1] not in (None, doc.get("direction")):
        key = f"{key}|direction={doc.get('direction')}"
        row = unit.execute("SELECT edition_id, direction FROM edition WHERE edition_key = %s", (key,))
    if row and unit.execute("SELECT 1 FROM edition_work WHERE edition_id = %s AND work_id = %s", (row[0][0], work_id)):
        key = f"{key}|version={public_id}"
        row = unit.execute("SELECT edition_id, direction FROM edition WHERE edition_key = %s", (key,))
    return key, (row[0][0] if row else None)


def _create_edition(unit, key, doc):
    lang = doc.get("actualLanguage") or doc.get("language")
    legacy = doc.get("language")
    family = doc.get("languageFamilyName")
    family = family if family and family != _derived_family(lang, legacy) else None
    cols = ["edition_key", "title", "language", "direction", "language_family_name"]
    vals = [key, doc["versionTitle"], lang, doc.get("direction"), family]
    for field, col in EDITION_FIELDS.items():
        cols.append(col)
        vals.append(_column_value(field, doc.get(field)))
    rows = unit.execute(
        f"INSERT INTO edition ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))}) RETURNING edition_id",
        tuple(vals),
    )
    edition_id = rows[0][0]
    unit.execute(
        "INSERT INTO text_model_migration.id_map (entity, key, id) VALUES ('edition', %s, %s) "
        "ON CONFLICT (entity, key) DO UPDATE SET id = EXCLUDED.id",
        (key, edition_id),
    )
    return edition_id


def _works_of(unit, edition_id):
    return [r[0] for r in unit.execute("SELECT work_id FROM edition_work WHERE edition_id = %s", (edition_id,))]


def _overrides(unit, edition_id, work_id, doc):
    """{override column: value} of this work against its edition (see the module docstring)."""
    others = [w for w in _works_of(unit, edition_id) if w != work_id]
    cols = list(EDITION_FIELDS.values())
    edition = dict(zip(cols, unit.execute(f"SELECT {', '.join(cols)} FROM edition WHERE edition_id = %s",
                                          (edition_id,))[0]))  # fmt: skip
    out = {}
    for field, col in EDITION_FIELDS.items():
        value = _column_value(field, doc.get(field))
        if not others:
            if edition[col] != value:
                unit.execute(f"UPDATE edition SET {col} = %s WHERE edition_id = %s", (value, edition_id))
            out[col] = None
            continue
        kind = edition_rules.EDITION_FIELDS[field][1]
        if edition_rules.canon(doc.get(field), kind) == edition_rules.canon(edition[col], kind):
            out[col] = None
        elif value is None:
            out[col] = "" if kind != "bool" else None
        else:
            out[col] = value
    return out


def save_version(unit, work_id, work_title, doc, public_id=None, original=None) -> tuple[int, str]:
    """Create or update the EDITION_WORK (and, where the rule says so, EDITION) of a version document `doc` (the
    metadata `Version.save` would store; `chapter` is not read). `public_id`: the version's id when it exists;
    `original`: its identity fields as loaded (to see an identity change). Returns (edition_id, public_id)."""
    is_new = public_id is None or not unit.execute("SELECT 1 FROM edition_work WHERE public_id = %s", (public_id,))
    public_id = public_id or str(ObjectId())
    if is_new:
        key, edition_id = place(unit, work_id, work_title, doc, public_id)
        if edition_id is None:
            edition_id = _create_edition(unit, key, doc)
        unit.execute(
            "INSERT INTO edition_work (edition_id, work_id, public_id) VALUES (%s, %s, %s)",
            (edition_id, work_id, public_id),
        )
    else:
        edition_id = unit.execute("SELECT edition_id FROM edition_work WHERE public_id = %s", (public_id,))[0][0]
        changed = original is not None and any(original.get(f) != doc.get(f) for f in IDENTITY_FIELDS)
        if changed:
            edition_id = _change_identity(unit, work_id, work_title, doc, public_id, edition_id)
    values = _per_work_values(doc)
    values.update(_overrides(unit, edition_id, work_id, doc))
    sets = ", ".join(f"{c} = %s" for c in values)
    unit.execute(f"UPDATE edition_work SET {sets} WHERE public_id = %s", (*values.values(), public_id))
    unit.touch_work(work_id, work_title, view=False)
    return edition_id, public_id


def _change_identity(unit, work_id, work_title, doc, public_id, edition_id):
    """The version's versionTitle, language or direction changed. Alone in its edition: the edition itself changes
    (and is re-keyed by the rule; joining an existing edition when the rule says so). Shared: the version leaves for
    the edition the rule places it in. Its chunk-editions and history follow (see the module docstring)."""
    alone = _works_of(unit, edition_id) == [work_id]
    key, target = place(unit, work_id, work_title, doc, public_id, exclude_edition=edition_id)
    if alone and target is None:
        lang = doc.get("actualLanguage") or doc.get("language")
        family = doc.get("languageFamilyName")
        family = family if family and family != _derived_family(lang, doc.get("language")) else None
        old_key = unit.execute("SELECT edition_key FROM edition WHERE edition_id = %s", (edition_id,))[0][0]
        unit.execute(
            "UPDATE edition SET edition_key = %s, title = %s, language = %s, direction = %s, language_family_name = %s "
            "WHERE edition_id = %s",
            (key, doc["versionTitle"], lang, doc.get("direction"), family, edition_id),
        )
        unit.execute("UPDATE text_model_migration.id_map SET key = %s WHERE entity = 'edition' AND key = %s",
                     (key, old_key))  # fmt: skip
        unit.touch_work(work_id, work_title, view=True)
        return edition_id
    if target is None:
        target = _create_edition(unit, key, doc)
    pair_changed = _edition_pair(unit, edition_id) != _edition_pair(unit, target)
    move_work_edition(unit, work_id, edition_id, target)
    unit.execute("UPDATE edition_work SET edition_id = %s WHERE public_id = %s", (target, public_id))
    if pair_changed:  # the strings render differently under the new edition's pair: the stored rendering follows
        from text_model.repository import write_text

        write_text.rerender_edition(unit, work_id, target)
    # link-end details and targets name an edition: the cells they point at moved away from it (or to it)
    from text_model.repository import served_offsets

    served_offsets.refresh(unit, work_id=work_id)
    delete_orphan_editions(unit, [edition_id])
    unit.touch_work(work_id, work_title, view=True)
    return target


def move_work_edition(unit, work_id, old_edition, new_edition):
    """The chunk-editions and text history of one work move from one edition to another (an identity change). The
    stored rendering (`chunk_edition_html`) follows its chunk-edition (ON UPDATE CASCADE, migration 0021)."""
    chunks = "SELECT chunk_id FROM chunk WHERE work_id = %s"
    unit.execute(f"UPDATE chunk_edition SET edition_id = %s WHERE edition_id = %s AND chunk_id IN ({chunks})",
                 (new_edition, old_edition, work_id))  # fmt: skip
    unit.execute(
        f"UPDATE chunk_edition_history SET edition_id = %s WHERE edition_id = %s AND chunk_id IN ({chunks})",
        (new_edition, old_edition, work_id),
    )


_EDITION_PAIR_SQL = "SELECT dibbur_hamatchil_close, dibbur_hamatchil_separator FROM edition WHERE edition_id = %s"


def _edition_pair(unit, edition_id):
    """The edition's own dibbur hamatchil pair (the part of the rules in force that a move between editions can
    change; the work's override stays on its EDITION_WORK row)."""
    rows = unit.execute(_EDITION_PAIR_SQL, (edition_id,))
    return tuple(rows[0]) if rows else (None, None)


def delete_orphan_editions(unit, edition_ids):
    """Delete the editions of `edition_ids` that no work holds and nothing names (see EDITION_REFERENCES)."""
    edition_ids = [e for e in dict.fromkeys(edition_ids) if e is not None]
    if not edition_ids:
        return
    conds = " AND ".join(f"NOT EXISTS (SELECT 1 FROM {t} r WHERE r.{c} = e.edition_id)" for t, c in EDITION_REFERENCES)
    gone = unit.execute(
        f"""DELETE FROM edition e WHERE e.edition_id = ANY(%s)
              AND NOT EXISTS (SELECT 1 FROM edition_work ew WHERE ew.edition_id = e.edition_id) AND {conds}
            RETURNING edition_key""",
        (edition_ids,),
    )
    keys = [r[0] for r in gone or []]
    if keys:
        unit.execute("DELETE FROM text_model_migration.id_map WHERE entity = 'edition' AND key = ANY(%s)", (keys,))


def delete_version(unit, work_id, work_title, public_id):
    """Delete one version: its text (chunk-editions; placements no edition has text at any more are vacated or
    removed), its EDITION_WORK, and its edition if nothing names it any more. Its text history stays."""
    from text_model.repository import write_text

    row = unit.execute("SELECT edition_id FROM edition_work WHERE public_id = %s", (public_id,))
    if not row:
        return
    edition_id = row[0][0]
    write_text.delete_edition_text(unit, work_id, edition_id)
    unit.execute("DELETE FROM edition_work WHERE public_id = %s", (public_id,))
    delete_orphan_editions(unit, [edition_id])
    unit.touch_work(work_id, work_title, view=True)


__all__ = ["EDITION_WORK_COLUMNS", "delete_version", "save_version"]
