"""Word forms (`word_form` collection) -> WORD_FORM and WORD_FORM_LOOKUP: the index from a word as written in a text
to the dictionary entries it is a form of, read by the dictionary lookup (`/api/tm/words`,
text_model/repository/api_lexicon.py). Needs the `structures` domain (lexicon entries) and `texts` (chunks).

A form document `{form, c_form, generated_by, refs, lookups, language_code}` becomes:

* one WORD_FORM row: `form`, `consonantal_form` (`c_form`; null in 333 documents), `generated_by`, and
  `attested_chunk_ids`: the chunks of its `refs`, deduplicated and sorted. A segment ref gives its chunk; a range (or a
  section or a whole node) gives its FIRST chunk, so that "attested at a ref" keeps the old meaning, a string prefix of
  the stored ref (`refs: {$regex: "^<ref>"}`): `Genesis 1:1-3` is found from `Genesis 1:1` and not from `Genesis 1:2`
  (text_model/repository/api_lexicon.py builds the chunks a prefix covers). A ref that names no chunk (does not parse,
  or a segment without text) is left out and reported once per distinct ref (`ref_unresolved`).
  `language_code` (126,785 documents) is not kept: no lookup reads it (counted, `language_code_not_kept`).
* one WORD_FORM_LOOKUP row per entry a lookup names. A lookup `{headword, parent_lexicon[, strong_number][, primary]}`
  names the entries of that lexicon with that headword (Strong's dictionary repeats headwords: 30,426 lookups name
  more than one), narrowed by `strong_number` when given (544 lookups) -- the entries MongoDB's `$or` of lookups
  finds. `primary: true` (745 lookups) becomes `is_primary`. Two lookups of one form naming the same entry make one row
  (primary when either is). A lookup naming no entry is reported (`lookup_names_no_entry`) and has no row; its form is
  kept, since a form narrows the lookup at a ref whether or not it names an entry.

Ids are stable: WORD_FORM ids come from the id map (entity `word_form`, key the MongoDB `_id`). Units: `stale` (the
rows of forms no longer in MongoDB), then one unit per batch of `--batch-size` forms in `_id` order
(`forms:<first _id>`); each deletes the rows of its forms and writes them again, so a rerun (or `--resume`) leaves one
row per form. Rerun after `texts` or `structures` (chunk ids and entries are read at load time); `--truncate` of either
empties this domain first.
"""

from __future__ import annotations

from collections import defaultdict

from text_model.migration.base import Context, chunked

DESCRIPTION = "word forms: word_form and word_form_lookup"
ID_ENTITIES = ["word_form"]
REWRITTEN_TABLES = ("word_form", "word_form_lookup")
KNOWN_FIELDS = {"form", "c_form", "generated_by", "refs", "lookups", "language_code"}
LOOKUP_FIELDS = {"headword", "parent_lexicon", "strong_number", "primary"}
FORM_COLUMNS = ["word_form_id", "form", "consonantal_form", "generated_by", "attested_chunk_ids"]
LOOKUP_COLUMNS = ["word_form_id", "lexicon_entry_id", "is_primary"]


def truncate(ctx: Context):
    ctx.execute("DELETE FROM word_form_lookup")
    ctx.execute("DELETE FROM word_form")


# ---- what a form points at -----------------------------------------------------------------------------------------


def entries_by_headword(ctx: Context) -> dict:
    """(lexicon name, headword) -> [(lexicon_entry_id, strong_number or None)] in id order."""
    out = defaultdict(list)
    rows = ctx.execute(
        "SELECT x.name, e.headword, e.lexicon_entry_id, e.content ->> 'strong_number' "
        "FROM lexicon_entry e JOIN lexicon x ON x.lexicon_id = e.lexicon_id ORDER BY e.lexicon_entry_id"
    )
    ctx.conn.rollback()
    for name, headword, entry_id, strong in rows:
        out[(name, headword)].append((entry_id, strong))
    return out


def resolve_refs(ctx: Context) -> dict:
    """Every distinct ref of the forms -> its chunk id (a segment's, or the first of a range / section / node), or
    None. Reports each ref that names no chunk once, and counts the kinds."""
    from text_model.migration.refs import RefResolver

    refs = set()
    for d in ctx.mongo.word_form.find({"refs": {"$type": "array"}}, {"refs": 1, "_id": 0}):
        refs.update(r for r in d["refs"] if isinstance(r, str))
    ctx.log(f"resolving {len(refs):,} distinct refs")
    resolver = RefResolver(ctx)
    out = {}
    for tref in sorted(refs):  # sorted: the refs of one node come together (the resolver caches nodes)
        r = resolver.resolve(tref)
        chunk = r.chunk_id if r.kind == "chunk" else r.start_chunk_id
        if r.kind == "unresolved" or chunk is None:
            ctx.stat(f"refs_unresolved:{r.reason}")
            ctx.problem("ref_unresolved", tref, r.reason, entity="word_form", severity="warning")
            out[tref] = None
            continue
        ctx.stat(f"refs_resolved:{r.kind}")
        if r.normal is not None and r.normal != tref:
            # the old lookup matched the stored string; the chunk is matched through the normal form
            ctx.stat("refs_not_in_normal_form")
            ctx.problem("ref_not_in_normal_form", tref, r.normal, entity="word_form", severity="info")
        out[tref] = chunk
    ctx.conn.rollback()
    return out


# ---- units ---------------------------------------------------------------------------------------------------------


def form_rows(ctx: Context, docs, ids: dict, chunks: dict, entries: dict) -> tuple[list, list]:
    """The WORD_FORM and WORD_FORM_LOOKUP rows of a batch of form documents."""
    forms, lookups = [], []
    for d in docs:
        key = str(d["_id"])
        ctx.check_known_fields(d, KNOWN_FIELDS, "word_form", key)
        form_id = ids[key]
        attested = None
        if isinstance(d.get("refs"), list):
            attested = sorted({c for r in d["refs"] if isinstance(r, str) and (c := chunks.get(r)) is not None})
            ctx.stat("refs_kept", sum(1 for r in d["refs"] if chunks.get(r) is not None))
            ctx.stat("refs_dropped", sum(1 for r in d["refs"] if chunks.get(r) is None))
        if d.get("language_code") is not None:
            ctx.stat("language_code_not_kept")
        forms.append((form_id, d["form"], d.get("c_form"), d.get("generated_by"), attested))
        named = {}  # entry id -> primary
        for lookup in d.get("lookups") or []:
            ctx.stat("lookups")
            if not isinstance(lookup, dict):
                ctx.problem("lookup_malformed", key, repr(lookup)[:200], entity="word_form_lookup")
                continue
            extra = set(lookup) - LOOKUP_FIELDS
            if extra:
                ctx.problem("unknown_field", key, {"lookup_fields": sorted(extra)}, entity="word_form_lookup")
            headword, lexicon = lookup.get("headword"), lookup.get("parent_lexicon")
            if not isinstance(headword, str) or not isinstance(lexicon, str):
                ctx.problem("lookup_malformed", key, repr(lookup)[:200], entity="word_form_lookup")
                continue
            hits = entries.get((lexicon, headword), [])
            strong = lookup.get("strong_number")
            if strong is not None:
                ctx.stat("lookups_with_strong_number")
                hits = [h for h in hits if h[1] == str(strong)]
            if not hits:
                ctx.stat("lookups_naming_no_entry")
                ctx.problem(
                    "lookup_names_no_entry",
                    key,
                    {"form": d["form"], "headword": headword, "lexicon": lexicon, "strong_number": strong},
                    entity="word_form_lookup",
                    severity="warning",
                )
                continue
            if len(hits) > 1:
                ctx.stat("lookups_naming_several_entries")
            primary = lookup.get("primary") is True
            if primary:
                ctx.stat("lookups_primary")
            for entry_id, _ in hits:
                named[entry_id] = named.get(entry_id, False) or primary
        lookups.extend((form_id, entry_id, primary) for entry_id, primary in named.items())
    return forms, lookups


def load_batch(ctx: Context, unit, payload) -> int:
    keys, chunks, entries = payload
    from bson import ObjectId

    docs = list(ctx.mongo.word_form.find({"_id": {"$in": [ObjectId(k) for k in keys]}}).sort("_id", 1))
    ids = ctx.ids.get_or_create_many("word_form", [str(d["_id"]) for d in docs], "word_form")
    forms, lookups = form_rows(ctx, docs, ids, chunks, entries)
    form_ids = list(ids.values())
    ctx.execute("DELETE FROM word_form_lookup WHERE word_form_id = ANY(%s)", (form_ids,))
    ctx.execute("DELETE FROM word_form WHERE word_form_id = ANY(%s)", (form_ids,))
    n = ctx.copy("word_form", FORM_COLUMNS, forms)
    n += ctx.copy("word_form_lookup", LOOKUP_COLUMNS, lookups)
    ctx.unit_counts = {"forms": len(forms), "lookup_rows": len(lookups)}
    return n


def delete_stale(ctx: Context, unit, keys) -> int:
    """The rows of forms whose MongoDB document is gone."""
    known = ctx.ids.load("word_form")
    current = {known[k] for k in keys if k in known}
    stored = [i for (i,) in ctx.execute("SELECT word_form_id FROM word_form")]
    stale = [i for i in stored if i not in current]
    if stale:
        ctx.execute("DELETE FROM word_form_lookup WHERE word_form_id = ANY(%s)", (stale,))
        ctx.execute("DELETE FROM word_form WHERE word_form_id = ANY(%s)", (stale,))
    ctx.stat("stale_forms_deleted", len(stale))
    return len(stale)


def load(ctx: Context):
    keys = [str(d["_id"]) for d in ctx.mongo.word_form.find({}, {"_id": 1}).sort("_id", 1)]
    ctx.log(f"{len(keys):,} word forms")
    entries = entries_by_headword(ctx)
    chunks = resolve_refs(ctx)
    batches = list(chunked(keys, ctx.options.batch_size))
    units = [("stale", keys)] + [(f"forms:{b[0]}", (b, chunks, entries)) for b in batches]
    ctx.run_units(
        units,
        lambda c, k, p: delete_stale(c, k, p) if k == "stale" else load_batch(c, k, p),
        total=len(units),
        label="units",
    )


def reconcile(ctx: Context) -> list[dict]:
    m = ctx.mongo.word_form
    lookups = next(
        iter(
            m.aggregate(
                [
                    {"$project": {"n": {"$size": {"$ifNull": ["$lookups", []]}}}},
                    {"$group": {"_id": None, "n": {"$sum": "$n"}}},
                ]
            )
        ),
        {"n": 0},
    )["n"]
    return [
        {"table": "word_form", "mongo": m.count_documents({}), "pg": ctx.table_count("word_form")},
        {
            "table": "word_form (with attested chunks)",
            "mongo": m.count_documents({"refs": {"$type": "array"}}),
            "pg": ctx.table_count("word_form", "WHERE attested_chunk_ids IS NOT NULL"),
        },
        {
            "table": "word_form_lookup",
            "mongo": lookups,
            "pg": ctx.table_count("word_form_lookup"),
            "note": "Mongo: lookups; Postgres: one row per entry a lookup names (a lookup naming no entry has none)",
        },
        {
            "table": "word_form_lookup (primary)",
            "mongo": m.count_documents({"lookups.primary": True}),
            "pg": ctx.table_count("word_form_lookup", "WHERE is_primary"),
            "note": "Mongo: forms with a primary lookup; Postgres: primary rows",
        },
    ]
