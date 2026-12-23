"""Compare the topics loaded into Postgres against what Mongo serves.

For a random sample of topics plus every person / author topic (or all topics with --all), rebuilds from Postgres the
dict that `Topic.contents(with_html=True)` returns from the Mongo document and diffs it field by field. Also compares
the topic links, link types and data sources as multisets.

    ./venv/bin/python -m text_model.migration.topics_compare [--sample 500] [--all] [--seed 1]

Expected differences are normalised on the Mongo side before the diff and counted separately (see NORMALISATIONS);
everything else is reported by field with counts and examples.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict

from text_model.migration.topics import EXTERNAL_LINK_KINDS, PERSON_TYPED

# Fields the design explicitly drops or derives: not compared.
IGNORED_FIELDS = {
    "numSources": "derived: TOPIC_STAT (later)",
    "numSourceSheets": "derived: TOPIC_STAT (later)",
    "ref": "replaced by parasha_anchor_id (stub: needs anchors)",
}
NORMALISATIONS = [
    "properties.*.data_source spelling is read back as dataSource",
    "birthYear / deathYear stored as strings in Mongo come back as integers",
    "titles: the misspelled `transliteratoin` key is dropped; primary 'true' (string) is read as true; "
    "absent and false flags are the same",
    "description / categoryDescription: absent key, empty dict and None-valued languages are the same; "
    "keys with a value are compared exactly",
    "alt_ids.rav_rabi is a bool in Mongo and the text 'true'/'false' in Postgres; compared as bool",
    "displayOrder compared numerically (int/float/numeric)",
]
REVERSE_LINK_KINDS = {v: k for k, v in EXTERNAL_LINK_KINDS.items()}
REVERSE_TYPED = {col: key for key, (col, _) in PERSON_TYPED.items()}


def _j(value):
    """Django's connection returns jsonb as text."""
    return json.loads(value) if isinstance(value, str) else value


def _norm_lang_dict(d):
    return {k: v for k, v in (d or {}).items() if v is not None}


def normalise_expected(c):
    """Mongo-side normalisation (see NORMALISATIONS); returns a new dict without the ignored fields."""
    c = {k: v for k, v in c.items() if k not in IGNORED_FIELDS}
    titles = []
    for t in c.get("titles", []):
        t = {k: v for k, v in t.items() if k != "transliteratoin"}
        for flag in ("primary", "transliteration", "fromTerm"):
            if flag in t:
                t[flag] = t[flag] in (True, "true")
                if not t[flag]:
                    del t[flag]
        titles.append(t)
    c["titles"] = titles
    for key in ("description", "categoryDescription"):
        c[key] = _norm_lang_dict(c.get(key))
    if "properties" in c and isinstance(c["properties"], dict):
        props = {}
        for k, v in c["properties"].items():
            if isinstance(v, dict):
                v = dict(v)
                if "data_source" in v:
                    v["dataSource"] = v.pop("data_source")
                if (
                    k in ("birthYear", "deathYear")
                    and isinstance(v.get("value"), str)
                    and v["value"].strip().lstrip("-").isdigit()
                ):
                    v["value"] = int(v["value"].strip())
            props[k] = v
        c["properties"] = props
    if "alt_ids" in c and isinstance(c["alt_ids"], dict):
        c["alt_ids"] = dict(c["alt_ids"])
    if "displayOrder" in c:
        c["displayOrder"] = float(c["displayOrder"])
    return c


def fetch_postgres(cur, slugs):
    """Rebuilds, for each slug, the contents dict from Postgres rows."""
    cur.execute(
        "SELECT topic_id, slug, external_links, subclass, description_en, description_he, category_description_en, "
        "category_description_he, is_description_published, is_top_level, display_position, is_displayed, "
        "is_ambiguous, is_promotable, data_source_slug, parasha_name, portal_slug, image_url, image_caption_en, "
        "image_caption_he, secondary_image_url, extra_properties FROM django_topics_topic WHERE slug = ANY(%s)",
        (slugs,),
    )
    topics = {r[0]: r for r in cur.fetchall()}
    ids = list(topics)
    titles = defaultdict(list)
    cur.execute(
        "SELECT topic_id, language, title_text, is_primary, is_transliteration, disambiguation, is_from_term FROM topic_title "
        "WHERE topic_id = ANY(%s) ORDER BY topic_title_id",
        (ids,),
    )
    for tid, lang, text, primary, translit, disamb, from_term in cur.fetchall():
        t = {"lang": lang, "text": text}
        if primary:
            t["primary"] = True
        if translit:
            t["transliteration"] = True
        if disamb is not None:
            t["disambiguation"] = disamb
        if from_term:
            t["fromTerm"] = True
        titles[tid].append(t)
    alts = defaultdict(dict)
    cur.execute("SELECT topic_id, scheme, value FROM topic_alt_id WHERE topic_id = ANY(%s)", (ids,))
    for tid, scheme, value in cur.fetchall():
        alts[tid][scheme] = (value == "true") if scheme == "rav_rabi" else value
    links = defaultdict(dict)
    for tid, r in topics.items():
        for kind, e in (_j(r[2]) or {}).items():
            links[tid][REVERSE_LINK_KINDS[kind]] = {"value": e.get("url"), "dataSource": e.get("data_source_slug")}
    cols = [
        "birth_year",
        "death_year",
        "birth_year_is_approx",
        "death_year_is_approx",
        "birth_place_key",
        "death_place_key",
        "era",
        "generation",
        "sex",
        "bio_en",
        "bio_he",
        "property_sources",
    ]
    people = {}
    cur.execute(f"SELECT topic_id, {', '.join(cols)} FROM person_topic WHERE topic_id = ANY(%s)", (ids,))
    for row in cur.fetchall():
        people[row[0]] = dict(zip(cols, row[1:], strict=True))
    out = {}
    for tid, r in topics.items():
        (_, slug, _ext, subclass, d_en, d_he, cd_en, cd_he, published, top, pos, shown, ambiguous, promotable,
         data_source, parasha, portal, img, cap_en, cap_he, sec_img, extra) = r  # fmt: skip
        c = {"slug": slug}
        c["titles"] = titles[tid]
        # the en_title / he_title mirrors are gone (owner ruling 2026-11-26); the primary titles stand in for them
        is_amb = bool(ambiguous)
        from text_model.migration.topics import primary_title_with_disambiguation

        en_title = primary_title_with_disambiguation(titles[tid], "en", is_amb)
        he_title = primary_title_with_disambiguation(titles[tid], "he", is_amb)
        c.update({"primaryTitle": {"en": en_title, "he": he_title}, "en": en_title, "he": he_title})
        if subclass:
            c["subclass"] = subclass
        for key, (en, he) in (("description", (d_en, d_he)), ("categoryDescription", (cd_en, cd_he))):
            c[key] = {k: v for k, v in (("en", en), ("he", he)) if v is not None}
        for key, value in (
            ("description_published", published), ("isTopLevelDisplay", top), ("shouldDisplay", shown),
            ("isAmbiguous", ambiguous), ("good_to_promote", promotable), ("data_source", data_source),
            ("parasha", parasha), ("portal_slug", portal), ("secondary_image_uri", sec_img),
        ):  # fmt: skip
            if value is not None:
                c[key] = value
        if pos is not None:
            c["displayOrder"] = float(pos)
        if img is not None:
            c["image"] = {"image_uri": img, "image_caption": {"en": cap_en, "he": cap_he}}
        if tid in alts:
            c["alt_ids"] = alts[tid]
        props = dict(links.get(tid, {}))
        person = people.get(tid)
        if person:
            sources = _j(person["property_sources"]) or {}
            for col, key in REVERSE_TYPED.items():
                if person[col] is not None:
                    props[key] = {"value": person[col], "dataSource": sources.get(key)}
        for k, v in (_j(extra) or {}).items():
            props[k] = v
        if props:
            c["properties"] = props
        out[slug] = c
    return out


def diff_fields(expected, actual):
    """Yields (field, expected, actual) for every top-level field that differs; `properties` per property."""
    for key in sorted(set(expected) | set(actual)):
        if key == "properties":
            e, a = expected.get(key, {}), actual.get(key, {})
            for pk in sorted(set(e) | set(a)):
                if e.get(pk, "<absent>") != a.get(pk, "<absent>"):
                    yield f"properties.{pk}", e.get(pk, "<absent>"), a.get(pk, "<absent>")
        elif expected.get(key, "<absent>") != actual.get(key, "<absent>"):
            yield key, expected.get(key, "<absent>"), actual.get(key, "<absent>")


def compare_topics(mongo, cur, sample, all_topics, seed):
    from sefaria.model.topic import AuthorTopic, PersonTopic, Topic

    docs = list(mongo.topics.find({}, {"slug": 1, "subclass": 1}))
    rng = random.Random(seed)
    people = [d["slug"] for d in docs if d.get("subclass") in ("person", "author") and d.get("slug")]
    chosen = (
        {d["slug"] for d in docs if d.get("slug")}
        if all_topics
        else set(people) | set(rng.sample([d["slug"] for d in docs if d.get("slug")], sample))
    )
    chosen = sorted(chosen)
    cur.execute("SELECT slug FROM django_topics_topic")
    in_pg = {r[0] for r in cur.fetchall()}
    mismatches, examples, compared, not_migrated = Counter(), defaultdict(list), 0, []
    classes = {"person": PersonTopic, "author": AuthorTopic}
    for i in range(0, len(chosen), 2000):
        part = chosen[i : i + 2000]
        pg = fetch_postgres(cur, [s for s in part if s in in_pg])
        for doc in mongo.topics.find({"slug": {"$in": part}}):
            slug = doc["slug"]
            if slug not in pg:
                not_migrated.append(slug)
                continue
            topic = classes.get(doc.get("subclass"), Topic)(attrs=doc)
            expected = normalise_expected(topic.contents(with_html=True))
            compared += 1
            for field_name, e, a in diff_fields(expected, pg[slug]):
                mismatches[field_name] += 1
                if len(examples[field_name]) < 3:
                    examples[field_name].append((slug, str(e)[:150], str(a)[:150]))
    return compared, mismatches, examples, not_migrated


def compare_links(mongo, cur):
    """Multiset comparison of intra-topic links, with dangling ends resolved as the loader does."""
    slugs = {d["slug"] for d in mongo.topics.find({}, {"slug": 1}) if d.get("slug") and len(d["slug"]) <= 255}
    old = defaultdict(set)
    for d in mongo.topics.find({"alt_ids._old_slug": {"$exists": True}}, {"slug": 1, "alt_ids": 1}):
        old[d["alt_ids"]["_old_slug"]].add(d["slug"])

    def end(slug):
        if slug in slugs:
            return slug
        targets = [s for s in old.get(slug, ()) if s in slugs]
        return targets[0] if len(targets) == 1 else None

    expected = Counter()
    for doc in mongo.topic_links.find({"class": "intraTopic"}):
        order = doc.get("order")
        expected[
            (
                end(doc["fromTopic"]),
                end(doc["toTopic"]),
                doc["linkType"],
                doc["dataSource"],
                doc.get("generatedBy"),
                doc.get("isJudgementCall"),
                repr(sorted(order.items())) if order is not None else None,
            )
        ] += 1
    actual = Counter()
    cur.execute(
        "SELECT f.slug, t.slug, lt.slug, ds.slug, l.generated_by, l.is_judgement_call, l.ranking_scores FROM topic_link l "
        "LEFT JOIN django_topics_topic f ON f.topic_id = l.from_topic_id LEFT JOIN django_topics_topic t ON t.topic_id = l.to_topic_id "
        "JOIN topic_link_type lt ON lt.topic_link_type_id = l.topic_link_type_id "
        "LEFT JOIN topic_data_source ds ON ds.topic_data_source_id = l.topic_data_source_id"
    )
    for f, t, lt, ds, gen, judge, order in cur.fetchall():
        order = _j(order)
        actual[(f, t, lt, ds, gen, judge, repr(sorted(order.items())) if order is not None else None)] += 1
    return (
        sum(expected.values()),
        sum(actual.values()),
        sum((expected - actual).values()),
        sum((actual - expected).values()),
        list((expected - actual).items())[:3],
        list((actual - expected).items())[:3],
    )


def compare_link_types(mongo, cur):
    cur.execute(
        "SELECT lt.slug, inverse_slug, display_name_en, display_name_he, inverse_display_name_en, inverse_display_name_he, is_displayed, is_inverse_displayed, is_group_related, alt_ids, topic_link_type_id FROM topic_link_type lt"
    )
    pg = {r[0]: r for r in cur.fetchall()}
    cur.execute("SELECT topic_link_type_id, scope FROM topic_link_type")
    scope = defaultdict(lambda: {"from": set(), "to": set()})
    for lt_id, value in cur.fetchall():
        for side, slugs in (_j(value) or {}).items():
            scope[lt_id][side].update(slugs)
    bad = Counter()
    for doc in mongo.topic_link_types.find():
        r = pg.get(doc["slug"])
        if r is None:
            bad["missing"] += 1
            continue
        if r[1] != doc["inverseSlug"]:
            bad["inverseSlug"] += 1
        if (r[2], r[3]) != (doc["displayName"].get("en"), doc["displayName"].get("he")):
            bad["displayName"] += 1
        if (r[4], r[5]) != (doc["inverseDisplayName"].get("en"), doc["inverseDisplayName"].get("he")):
            bad["inverseDisplayName"] += 1
        if (r[6], r[7], r[8]) != (doc.get("shouldDisplay"), doc.get("inverseShouldDisplay"), doc.get("groupRelated")):
            bad["flags"] += 1
        if (_j(r[9]) or {}) != {k: doc[k] for k in ("alt_ids", "inverse_alt_ids") if k in doc}:
            bad["alt_ids"] += 1
        if scope[r[10]]["from"] != set(doc.get("validFrom", [])) or scope[r[10]]["to"] != set(doc.get("validTo", [])):
            bad["scope"] += 1
    return len(pg), dict(bad)


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--sample", type=int, default=500)
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    import django

    django.setup()
    from django.db import connections

    from sefaria.system.database import db as mongo

    connections["text_model"].ensure_connection()
    cur = connections["text_model"].connection.cursor()
    compared, mismatches, examples, not_migrated = compare_topics(mongo, cur, args.sample, args.all, args.seed)
    print(f"Topics compared: {compared}; not in Postgres (not migrated): {len(not_migrated)}")
    print(f"Ignored fields: {IGNORED_FIELDS}")
    print("Normalisations:", *NORMALISATIONS, sep="\n  - ")
    if not mismatches:
        print("No field mismatches.")
    for field_name, n in mismatches.most_common():
        print(f"MISMATCH {field_name}: {n}")
        for slug, e, a in examples[field_name]:
            print(f"    {slug}\n      expected {e}\n      actual   {a}")
    exp, act, missing, extra, ex_missing, ex_extra = compare_links(mongo, cur)
    print(f"Topic links: mongo {exp}, postgres {act}, in mongo only {missing}, in postgres only {extra}")
    for x in ex_missing + ex_extra:
        print("   ", x)
    print("Link types:", compare_link_types(mongo, cur))
    return 0


if __name__ == "__main__":
    sys.exit(main())
