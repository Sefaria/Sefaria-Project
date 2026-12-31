"""Mongo -> Postgres loader for the TOPICS domain (complete-model.md section 6.2).

Loads: topic (the existing `django_topics_topic` rows, updated by slug, missing ones inserted), topic_title,
topic_alt_id, person_topic, topic_external_link, topic_data_source, topic_link_type, topic_link_type_scope,
topic_link (intra-topic links), the pools (library / sheets derived from the ref-topic links) and, as a separate
explicitly selected step, the pool / topic-of-the-day / seasonal-topic rows of the default (SQLite) database.

Out of scope here (they need ref resolution; implemented in `ref_topic_links.py`, domain `ref_topic_links`):
ref_topic_link, ref_topic_link_description, resource_target rows, topic.parasha_anchor_id, work_author, topic_stat.

Design rules (owner requirements):

* No local paths or hosts. Mongo is Sefaria's normal `sefaria.system.database.db`; Postgres is the `text_model` alias.
* Never assumes empty tables. Topics, link types, data sources and pools are upserted by slug / name. Pool,
  topic-of-the-day and seasonal rows are only ever inserted (ON CONFLICT DO NOTHING), never deleted. Rows that
  belong to this loader alone (titles, alt ids, person rows, external links, scopes, intra-topic links) are
  deleted and rewritten. Topics that exist in Postgres but not in Mongo are left alone and reported.
* Closed mappings: every key on a topic, title, link, link type or data source document that is not handled is
  recorded as problem `unknown_field` (key plus an example). Unexpected types, unknown subclasses, unknown link
  classes, duplicate slugs and dangling slugs have their own stable codes. One bad document is recorded and
  skipped; it never stops the run.
* `validate_only=True` runs every transform and check and writes nothing (Postgres is only read, if given).
* Streams Mongo cursors in batches; the only whole-run state is the slug -> id map.
* The loader never commits. The caller owns the transaction (`run()` below does it with Django).

The persisted slug -> topic_id map is the topic table itself (`slug` is unique); later loaders query
`SELECT slug, topic_id FROM django_topics_topic`, or use `TopicIdMap` for the `_old_slug` fallback rules.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from dataclasses import dataclass, field

DOMAIN = "topics"
BATCH = 2000
PROBLEM_ROW_CAP = 5000  # stored rows per problem code (counts are always exact)
EXAMPLES_PER_CODE = 5
POOL_NAMES = ("library", "sheets", "torah_tab", "general_en", "general_he")

# ---------------------------------------------------------------------------------------------------------------
# Closed sets of known fields
# ---------------------------------------------------------------------------------------------------------------

TOPIC_FIELDS = {
    "_id", "slug", "titles", "numSources", "numSourceSheets", "description", "categoryDescription", "alt_ids",
    "subclass", "description_published", "properties", "data_source", "displayOrder", "image", "good_to_promote",
    "isTopLevelDisplay", "secondary_image_uri", "shouldDisplay", "isAmbiguous", "parasha", "ref", "portal_slug",
}  # fmt: skip
TITLE_FIELDS = {"lang", "text", "primary", "transliteration", "disambiguation", "fromTerm"}
LINK_FIELDS = {
    "_id",
    "toTopic",
    "linkType",
    "class",
    "dataSource",
    "fromTopic",
    "order",
    "generatedBy",
    "isJudgementCall",
}
LINK_TYPE_FIELDS = {
    "_id", "slug", "inverseSlug", "displayName", "inverseDisplayName", "pluralDisplayName", "inversePluralDisplayName",
    "alt_ids", "inverse_alt_ids", "shouldDisplay", "inverseShouldDisplay", "groupRelated", "inverseGroupRelated",
    "devDescription", "validFrom", "validTo",
}  # fmt: skip
DATA_SOURCE_FIELDS = {"_id", "slug", "displayName", "url", "description"}
PROPERTY_VALUE_FIELDS = {"value", "dataSource", "data_source"}
KNOWN_ALT_ID_SCHEMES = {"_temp_id", "_old_slug", "old-person-key", "wikidata", "rav_rabi", "bfo", "_temp_toc_id"}
SUBCLASSES = ("person", "author")

# Mongo property name -> (person_topic column, kind)
PERSON_TYPED = {
    "birthYear": ("birth_year", "int"),
    "deathYear": ("death_year", "int"),
    "birthYearIsApprox": ("birth_year_is_approx", "bool"),
    "deathYearIsApprox": ("death_year_is_approx", "bool"),
    "birthPlace": ("birth_place_key", "str"),
    "deathPlace": ("death_place_key", "str"),
    "era": ("era", "str"),
    "generation": ("generation", "str"),
    "sex": ("sex", "str"),
    "enBio": ("bio_en", "str"),
    "heBio": ("bio_he", "str"),
}
# Mongo property name -> topic_external_link.kind (any subclass)
EXTERNAL_LINK_KINDS = {
    "enWikiLink": "en_wiki",
    "heWikiLink": "he_wiki",
    "deWikiLink": "de_wiki",
    "frWikiLink": "fr_wiki",
    "esWikiLink": "es_wiki",
    "ruWikiLink": "ru_wiki",
    "jeLink": "je",
    "enNliLink": "en_nli",
    "heNliLink": "he_nli",
}
EXTRA_PROPERTIES = {"dedup_needed", "bonayich", "bonayich-bavli", "source"}

TOPIC_COLUMNS = [
    "slug", "subclass", "description_en", "description_he", "category_description_en",
    "category_description_he", "is_description_published", "is_top_level", "display_position",
    "is_displayed", "is_ambiguous", "is_promotable", "data_source_slug", "parasha_name", "portal_slug", "image_url",
    "image_caption_en", "image_caption_he", "secondary_image_url", "extra_properties", "external_links",
]  # fmt: skip
JSON_TOPIC_COLUMNS = {"extra_properties", "external_links"}
TITLE_COLUMNS = ["language", "title_text", "is_primary", "is_transliteration", "disambiguation", "is_from_term"]
PERSON_COLUMNS = [
    "birth_year", "death_year", "birth_year_is_approx", "death_year_is_approx", "birth_place_key", "death_place_key",
    "era", "generation", "sex", "bio_en", "bio_he", "property_sources",
]  # fmt: skip
LINK_TYPE_COLUMNS = [
    "slug", "inverse_slug", "display_name_en", "display_name_he", "inverse_display_name_en", "inverse_display_name_he",
    "plural_display_name_en", "plural_display_name_he", "inverse_plural_display_name_en",
    "inverse_plural_display_name_he", "is_displayed", "is_inverse_displayed", "is_group_related",
    "is_inverse_group_related", "dev_description", "alt_ids", "scope",
]  # fmt: skip

TABLES = [
    "django_topics_topic", "topic_title", "topic_alt_id", "person_topic", "topic_data_source",
    "topic_link_type", "topic_link", "django_topics_topicpool", "django_topics_topic_pools",
    "django_topics_topicoftheday", "django_topics_seasonaltopic",
]  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------
# Problems, stats
# ---------------------------------------------------------------------------------------------------------------


def _short(value, limit=160):
    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + "..."


class Problems:
    """Collects problems: exact count per code, a capped number of stored rows, a few examples per code."""

    def __init__(self, row_cap=PROBLEM_ROW_CAP):
        self.counts = Counter()
        self.rows = []
        self.examples = defaultdict(list)
        self._stored = Counter()
        self.row_cap = row_cap

    def add(self, entity, key, code, detail=""):
        detail = _short(detail) if not isinstance(detail, str) else detail
        self.counts[code] += 1
        if len(self.examples[code]) < EXAMPLES_PER_CODE:
            self.examples[code].append((entity, str(key), detail))
        if self._stored[code] < self.row_cap:
            self._stored[code] += 1
            self.rows.append((DOMAIN, entity, str(key), code, detail))

    def unknown_field(self, entity, key, field_name, value):
        self.add(entity, key, "unknown_field", f"{field_name} = {_short(value, 100)}")

    def unexpected_type(self, entity, key, field_name, value, expected):
        self.add(
            entity,
            key,
            "unexpected_type",
            f"{field_name}: expected {expected}, got {type(value).__name__} {_short(value, 60)}",
        )


class Timer:
    def __init__(self, log=print):
        self.start = time.time()
        self.stages = {}
        self.log = log

    def stage(self, name, started):
        self.stages[name] = time.time() - started

    def progress(self, message):
        self.log(f"[topics {time.time() - self.start:7.1f}s] {message}")


@dataclass
class Result:
    problems: Problems
    mongo_counts: dict = field(default_factory=dict)
    mapped_counts: dict = field(default_factory=dict)
    pg_counts: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    notes: list = field(default_factory=list)
    validate_only: bool = False


# ---------------------------------------------------------------------------------------------------------------
# Slug resolution (also for later loaders)
# ---------------------------------------------------------------------------------------------------------------


class TopicIdMap:
    """slug -> topic_id with the section 10 fallback: a slug that is not a topic is looked up as an `_old_slug`."""

    def __init__(self):
        self.slug_to_id = {}
        self.old_slug_targets = defaultdict(set)  # old slug -> {current slugs}

    def add_old_slug(self, old, slug):
        self.old_slug_targets[old].add(slug)

    def resolve(self, slug):
        """Returns (topic_id or None, how); how is direct, old_slug, ambiguous_old_slug or missing."""
        if slug in self.slug_to_id:
            return self.slug_to_id[slug], "direct"
        targets = [s for s in self.old_slug_targets.get(slug, ()) if s in self.slug_to_id]
        if len(targets) == 1:
            return self.slug_to_id[targets[0]], "old_slug"
        if len(targets) > 1:
            return None, "ambiguous_old_slug"
        return None, "missing"


# ---------------------------------------------------------------------------------------------------------------
# Pure mappers (no database access)
# ---------------------------------------------------------------------------------------------------------------


def _str_or_none(P, entity, key, field_name, value):
    if value is None or isinstance(value, str):
        return value
    P.unexpected_type(entity, key, field_name, value, "string")
    return None


def _bool_or_none(P, entity, key, field_name, value):
    if value is None or isinstance(value, bool):
        return value
    P.unexpected_type(entity, key, field_name, value, "bool")
    return None


def _number_or_none(P, entity, key, field_name, value):
    if value is None or (isinstance(value, (int, float)) and not isinstance(value, bool)):
        return value
    P.unexpected_type(entity, key, field_name, value, "number")
    return None


def _lang_pair(P, entity, key, field_name, value):
    """{en, he} dict -> (en, he); an empty dict (or missing) is (None, None)."""
    if value is None:
        return None, None
    if not isinstance(value, dict):
        P.unexpected_type(entity, key, field_name, value, "dict")
        return None, None
    for k, v in value.items():
        if k not in ("en", "he"):
            P.unknown_field(entity, key, f"{field_name}.{k}", v)
    return (
        _str_or_none(P, entity, key, f"{field_name}.en", value.get("en")),
        _str_or_none(P, entity, key, f"{field_name}.he", value.get("he")),
    )


def _truthy_flag(P, entity, key, field_name, value):
    """Title flags: True means set, absent means false. The one string 'true' is accepted and recorded."""
    if value is None or value is False:
        return False
    if value is True:
        return True
    if value == "true":
        P.add(entity, key, "title_flag_not_bool", f"{field_name} = 'true' read as true")
        return True
    P.unexpected_type(entity, key, field_name, value, "bool")
    return False


def primary_title_with_disambiguation(titles, lang, is_ambiguous):
    """Replicates Topic.get_primary_title (with disambiguation), which `Topic._pre_save` copies into the existing
    django_topics_topic.en_title / he_title mirror."""
    text = ""
    for t in titles:
        if t.get("lang") == lang and t.get("primary"):
            text = t.get("text") or ""
            break
    disambiguation = None
    for t in titles:
        if t.get("lang") == lang and t.get("text") == text:
            disambiguation = t.get("disambiguation")
            break
    if disambiguation:
        return f"{text} ({disambiguation})"
    if is_ambiguous and len(text) > 0:
        return text + " [Ambiguous]"
    return text


def map_titles(P, slug, titles):
    rows = []
    for t in titles:
        if not isinstance(t, dict):
            P.unexpected_type("topic.titles", slug, "titles[]", t, "dict")
            continue
        for k, v in t.items():
            if k == "transliteratoin":
                P.add(
                    "topic.titles",
                    slug,
                    "title_misspelled_flag",
                    f"key 'transliteratoin' = {v!r}; not read as transliteration, as today",
                )
            elif k not in TITLE_FIELDS:
                P.unknown_field("topic.titles", slug, f"titles[].{k}", v)
        text, lang = t.get("text"), t.get("lang")
        if not isinstance(text, str) or lang not in ("en", "he"):
            P.add("topic.titles", slug, "title_invalid", f"lang={lang!r} text={_short(text, 60)}")
            continue
        disambiguation = _str_or_none(P, "topic.titles", slug, "titles[].disambiguation", t.get("disambiguation"))
        rows.append(
            {
                "language": lang,
                "title_text": text,
                "is_primary": _truthy_flag(P, "topic.titles", slug, "primary", t.get("primary")),
                "is_transliteration": _truthy_flag(
                    P, "topic.titles", slug, "transliteration", t.get("transliteration")
                ),
                "disambiguation": disambiguation,
                "is_from_term": _truthy_flag(P, "topic.titles", slug, "fromTerm", t.get("fromTerm")),
            }
        )
    return rows


def _alt_id_value(P, slug, scheme, value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return value
    P.unexpected_type("topic.alt_ids", slug, scheme, value, "string or bool")
    return str(value)


def map_properties(P, slug, subclass, properties):
    """Returns (person_row or None, external_links, extra_properties dict)."""
    person = dict.fromkeys(PERSON_COLUMNS) if subclass else None
    sources = {}
    ext_links, extra = [], {}
    if properties is None:
        properties = {}
    if not isinstance(properties, dict):
        P.unexpected_type("topic.properties", slug, "properties", properties, "dict")
        return person, ext_links, extra
    for key, value in properties.items():
        if isinstance(value, dict):
            for k, v in value.items():
                if k not in PROPERTY_VALUE_FIELDS:
                    P.unknown_field("topic.properties", slug, f"properties.{key}.{k}", v)
            if "dataSource" not in value and "data_source" in value:
                P.add(
                    "topic.properties",
                    slug,
                    "property_data_source_spelling",
                    f"{key}: 'data_source' read as dataSource",
                )
            data_source = value.get("dataSource", value.get("data_source"))
            val = value.get("value")
            if "value" not in value:
                P.add("topic.properties", slug, "property_without_value", key)
        else:
            data_source, val = None, value
        if key in EXTERNAL_LINK_KINDS:
            url = _str_or_none(P, "topic.properties", slug, key, val)
            ds = _str_or_none(P, "topic.properties", slug, f"{key}.dataSource", data_source)
            if url is not None:
                ext_links.append({"kind": EXTERNAL_LINK_KINDS[key], "url": url, "data_source_slug": ds})
            continue
        if person is not None and key in PERSON_TYPED and isinstance(value, dict):
            column, kind = PERSON_TYPED[key]
            stored, ok = val, True
            if kind == "int" and val is not None:
                if isinstance(val, int) and not isinstance(val, bool):
                    stored = val
                elif isinstance(val, str) and re.fullmatch(r"-?\d+", val.strip()):
                    stored = int(val.strip())
                    P.add("topic.properties", slug, "person_year_cast_from_string", f"{key} = {val!r}")
                else:
                    ok = False
                    P.add("topic.properties", slug, "person_year_not_integer", f"{key} = {_short(val, 60)}")
            elif kind == "bool" and val is not None and not isinstance(val, bool):
                ok = False
                P.unexpected_type("topic.properties", slug, key, val, "bool")
            elif kind == "str" and val is not None and not isinstance(val, str):
                ok = False
                P.unexpected_type("topic.properties", slug, key, val, "string")
            if ok:
                person[column] = stored
                if data_source is not None:
                    sources[key] = data_source
                continue
            extra[key] = {"value": val, "dataSource": data_source}
            continue
        if key not in EXTRA_PROPERTIES and key not in PERSON_TYPED:
            P.unknown_field("topic.properties", slug, f"properties.{key}", value)
        if isinstance(value, dict):
            extra[key] = {"value": val, "dataSource": data_source}
        else:
            extra[key] = value  # bare string such as `source`
    if person is not None:
        person["property_sources"] = sources or None
    return person, ext_links, extra


def map_topic(doc, P):
    """One Mongo topic document -> dict(topic, titles, alt_ids, person, ext_links); None if it cannot migrate."""
    slug = doc.get("slug")
    if not isinstance(slug, str) or not slug.strip():
        # owner ruling 2026-11-26: an empty slug is skipped and flagged; long slugs load (the column is text)
        P.add("topic", doc.get("_id"), "empty_slug", f"slug = {_short(slug, 60)}; topic not migrated")
        return None
    if len(slug) > 255:
        P.add("topic", slug[:60], "long_slug", f"slug of {len(slug)} characters loaded as is (column widened)")
    unknown = {}
    for k, v in doc.items():
        if k not in TOPIC_FIELDS:
            P.unknown_field("topic", slug, k, v)
            unknown[k] = v
    titles = doc.get("titles")
    if not isinstance(titles, list):
        P.add("topic", slug, "missing_required", f"titles = {_short(titles, 60)}")
        titles = []
    subclass = doc.get("subclass")
    if subclass is not None and subclass not in SUBCLASSES:
        P.add("topic", slug, "unknown_subclass", f"subclass = {_short(subclass, 60)}; stored as null")
        subclass = None

    d = {"slug": slug}
    is_ambiguous = _bool_or_none(P, "topic", slug, "isAmbiguous", doc.get("isAmbiguous"))
    # the en_title / he_title mirrors are dropped (owner ruling 2026-11-26): the primary TOPIC_TITLE rows hold them
    d["subclass"] = subclass
    d["description_en"], d["description_he"] = _lang_pair(P, "topic", slug, "description", doc.get("description"))
    d["category_description_en"], d["category_description_he"] = _lang_pair(
        P, "topic", slug, "categoryDescription", doc.get("categoryDescription")
    )
    d["is_description_published"] = _bool_or_none(
        P, "topic", slug, "description_published", doc.get("description_published")
    )
    d["is_top_level"] = _bool_or_none(P, "topic", slug, "isTopLevelDisplay", doc.get("isTopLevelDisplay"))
    d["display_position"] = _number_or_none(P, "topic", slug, "displayOrder", doc.get("displayOrder"))
    d["is_displayed"] = _bool_or_none(P, "topic", slug, "shouldDisplay", doc.get("shouldDisplay"))
    d["is_ambiguous"] = is_ambiguous
    d["is_promotable"] = _bool_or_none(P, "topic", slug, "good_to_promote", doc.get("good_to_promote"))
    d["data_source_slug"] = _str_or_none(P, "topic", slug, "data_source", doc.get("data_source"))
    d["parasha_name"] = _str_or_none(P, "topic", slug, "parasha", doc.get("parasha"))
    d["portal_slug"] = _str_or_none(P, "topic", slug, "portal_slug", doc.get("portal_slug"))
    d["secondary_image_url"] = _str_or_none(P, "topic", slug, "secondary_image_uri", doc.get("secondary_image_uri"))
    image = doc.get("image")
    d["image_url"] = d["image_caption_en"] = d["image_caption_he"] = None
    if image is not None:
        if not isinstance(image, dict):
            P.unexpected_type("topic", slug, "image", image, "dict")
        else:
            for k, v in image.items():
                if k not in ("image_uri", "image_caption"):
                    P.unknown_field("topic", slug, f"image.{k}", v)
            d["image_url"] = _str_or_none(P, "topic", slug, "image.image_uri", image.get("image_uri"))
            d["image_caption_en"], d["image_caption_he"] = _lang_pair(
                P, "topic", slug, "image.image_caption", image.get("image_caption")
            )
    ref = doc.get("ref")
    if ref is not None and not isinstance(ref, dict):
        P.unexpected_type("topic", slug, "ref", ref, "dict")
    elif isinstance(ref, dict):
        for k, v in ref.items():
            if k not in ("en", "he", "url"):
                P.unknown_field("topic", slug, f"ref.{k}", v)

    person, ext_links, extra = map_properties(P, slug, subclass, doc.get("properties"))
    if unknown:
        extra["_unknown_fields"] = unknown
    d["extra_properties"] = extra or None

    alt_ids = []
    raw_alt = doc.get("alt_ids")
    if raw_alt is not None and not isinstance(raw_alt, dict):
        P.unexpected_type("topic", slug, "alt_ids", raw_alt, "dict")
    elif isinstance(raw_alt, dict):
        for scheme, value in raw_alt.items():
            if scheme not in KNOWN_ALT_ID_SCHEMES:
                P.add("topic.alt_ids", slug, "unknown_alt_id_scheme", f"{scheme} = {_short(value, 60)}; migrated")
            alt_ids.append({"scheme": scheme, "value": _alt_id_value(P, slug, scheme, value)})
    ext = {}
    for e in ext_links:
        if e["kind"] in ext:
            P.add("topic", slug, "duplicate_external_link_kind", e["kind"])
        ext[e["kind"]] = {"url": e["url"], "data_source_slug": e["data_source_slug"]}
    d["external_links"] = ext or None
    return {
        "slug": slug,
        "topic": d,
        "titles": map_titles(P, slug, titles),
        "alt_ids": alt_ids,
        "person": person,
        "ext_links": ext_links,
    }


def _display_name(P, entity, key, field_name, value):
    if value is None:
        return None, None
    if isinstance(value, str):
        P.add(
            entity, key, "display_name_is_string", f"{field_name} = {_short(value, 60)}; stored as English, Hebrew null"
        )
        return value, None
    return _lang_pair(P, entity, key, field_name, value)


def map_data_source(doc, P):
    slug = doc.get("slug")
    if not isinstance(slug, str) or not slug:
        P.add("topic_data_source", doc.get("_id"), "missing_required", "slug")
        return None
    for k, v in doc.items():
        if k not in DATA_SOURCE_FIELDS:
            P.unknown_field("topic_data_source", slug, k, v)
    en, he = _display_name(P, "topic_data_source", slug, "displayName", doc.get("displayName"))
    return {
        "slug": slug,
        "display_name_en": en,
        "display_name_he": he,
        "url": _str_or_none(P, "topic_data_source", slug, "url", doc.get("url")),
        "description": _str_or_none(P, "topic_data_source", slug, "description", doc.get("description")),
    }


def map_link_type(doc, P):
    """Returns (row, scope) where scope is a list of (side, topic_slug); None if the type cannot migrate."""
    slug, inverse = doc.get("slug"), doc.get("inverseSlug")
    if not isinstance(slug, str) or not slug or not isinstance(inverse, str) or not inverse:
        P.add(
            "topic_link_type",
            doc.get("_id"),
            "missing_required",
            f"slug={_short(slug, 40)} inverseSlug={_short(inverse, 40)}",
        )
        return None
    for k, v in doc.items():
        if k not in LINK_TYPE_FIELDS:
            P.unknown_field("topic_link_type", slug, k, v)
    E = "topic_link_type"
    row = {"slug": slug, "inverse_slug": inverse}
    row["display_name_en"], row["display_name_he"] = _display_name(P, E, slug, "displayName", doc.get("displayName"))
    row["inverse_display_name_en"], row["inverse_display_name_he"] = _display_name(
        P, E, slug, "inverseDisplayName", doc.get("inverseDisplayName")
    )
    row["plural_display_name_en"], row["plural_display_name_he"] = _display_name(
        P, E, slug, "pluralDisplayName", doc.get("pluralDisplayName")
    )
    row["inverse_plural_display_name_en"], row["inverse_plural_display_name_he"] = _display_name(
        P, E, slug, "inversePluralDisplayName", doc.get("inversePluralDisplayName")
    )
    row["is_displayed"] = _bool_or_none(P, E, slug, "shouldDisplay", doc.get("shouldDisplay"))
    row["is_inverse_displayed"] = _bool_or_none(P, E, slug, "inverseShouldDisplay", doc.get("inverseShouldDisplay"))
    row["is_group_related"] = _bool_or_none(P, E, slug, "groupRelated", doc.get("groupRelated"))
    row["is_inverse_group_related"] = _bool_or_none(P, E, slug, "inverseGroupRelated", doc.get("inverseGroupRelated"))
    row["dev_description"] = _str_or_none(P, E, slug, "devDescription", doc.get("devDescription"))
    alt = {}
    for src, name in (("alt_ids", "alt_ids"), ("inverse_alt_ids", "inverse_alt_ids")):
        if doc.get(src) is not None:
            if isinstance(doc[src], dict):
                alt[name] = doc[src]
            else:
                P.unexpected_type(E, slug, src, doc[src], "dict")
    row["alt_ids"] = alt or None
    scope = []
    for side, src in (("from", "validFrom"), ("to", "validTo")):
        value = doc.get(src)
        if value is None:
            continue
        if not isinstance(value, list):
            P.unexpected_type(E, slug, src, value, "list")
            continue
        for s in value:
            if isinstance(s, str):
                scope.append((side, s))
            else:
                P.unexpected_type(E, slug, f"{src}[]", s, "string")
    return row, scope


def map_topic_link(doc, idmap, link_types, data_sources, P):
    """One intraTopic link -> row dict, or None if it cannot migrate (no valid link type)."""
    key = str(doc.get("_id"))
    for k, v in doc.items():
        if k not in LINK_FIELDS:
            P.unknown_field("topic_link", key, k, v)
    link_type = doc.get("linkType")
    type_id = link_types.get(link_type) if isinstance(link_type, str) else None
    if type_id is None:
        P.add(
            "topic_link", key, "topic_link_unknown_link_type", f"linkType = {_short(link_type, 60)}; link not migrated"
        )
        return None
    ends = {}
    for side, field_name in (("from", "fromTopic"), ("to", "toTopic")):
        slug = doc.get(field_name)
        if not isinstance(slug, str) or not slug:
            P.add("topic_link", key, f"topic_link_{side}_topic_invalid", f"{field_name} = {_short(slug, 60)}; end null")
            ends[side] = None
            continue
        topic_id, how = idmap.resolve(slug)
        if how == "old_slug":
            P.add("topic_link", key, f"topic_link_{side}_topic_via_old_slug", f"{slug} mapped through _old_slug")
        elif how == "ambiguous_old_slug":
            P.add(
                "topic_link",
                key,
                f"topic_link_{side}_topic_ambiguous_old_slug",
                f"{slug} is the old slug of several topics; end null",
            )
        elif how == "missing":
            P.add("topic_link", key, f"topic_link_{side}_topic_missing", f"{slug} is not a topic; end null")
        ends[side] = topic_id
    data_source = doc.get("dataSource")
    ds_id = data_sources.get(data_source) if isinstance(data_source, str) else None
    if ds_id is None:
        P.add("topic_link", key, "topic_link_unknown_data_source", f"dataSource = {_short(data_source, 60)}; null")
    order = doc.get("order")
    if order is not None and not isinstance(order, dict):
        P.unexpected_type("topic_link", key, "order", order, "dict")
        order = None
    return {
        "from_topic_id": ends["from"],
        "to_topic_id": ends["to"],
        "topic_link_type_id": type_id,
        "topic_data_source_id": ds_id,
        "generated_by": _str_or_none(P, "topic_link", key, "generatedBy", doc.get("generatedBy")),
        "is_judgement_call": _bool_or_none(P, "topic_link", key, "isJudgementCall", doc.get("isJudgementCall")),
        "ranking_scores": order,
    }


# ---------------------------------------------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------------------------------------------


def _json(value):
    from psycopg2.extras import Json

    return None if value is None else Json(value, dumps=lambda o: json.dumps(o, default=str, ensure_ascii=False))


def _stream(collection, query, projection=None):
    cursor = collection.find(query, projection) if projection is not None else collection.find(query)
    return cursor.sort("_id", 1)


def _batches(iterable, size=BATCH):
    batch = []
    for item in iterable:
        batch.append(item)
        if len(batch) >= size:
            yield batch
            batch = []
    if batch:
        yield batch


class Writer:
    """Wraps the cursor so that validate-only mode never writes."""

    def __init__(self, cur, dry):
        self.cur, self.dry = cur, dry

    def values(self, sql, rows, template=None, fetch=False):
        from psycopg2.extras import execute_values

        if self.dry or not rows:
            return []
        return execute_values(self.cur, sql, rows, template=template, page_size=1000, fetch=fetch)

    def execute(self, sql, params=None):
        if not self.dry:
            self.cur.execute(sql, params)

    def read(self, sql, params=None):
        if self.cur is None:
            return []
        self.cur.execute(sql, params)
        return self.cur.fetchall()


ERROR_CODES = {"document_error", "unknown_field", "empty_slug", "missing_required", "unexpected_type"}


def ensure_problem_table(cur):
    """Problems go to the framework's table (owner ruling 2026-11-26), `text_model_migration.problem`."""
    from text_model.migration.base import SIDE_TABLES_SQL

    cur.execute(SIDE_TABLES_SQL)


def flush_problems(cur, problems, run_id=None):
    from psycopg2.extras import execute_values

    from text_model.migration.base import SIDE_SCHEMA

    ensure_problem_table(cur)
    cur.execute(f"DELETE FROM {SIDE_SCHEMA}.problem WHERE domain = %s", (DOMAIN,))
    rows = [
        (run_id, d, "*", e, k, c, "error" if c in ERROR_CODES else "warning", det) for d, e, k, c, det in problems.rows
    ]
    if rows:
        execute_values(
            cur,
            f"INSERT INTO {SIDE_SCHEMA}.problem (run_id, domain, unit, entity, key, code, severity, detail) VALUES %s",
            rows,
            page_size=1000,
        )


# ---------------------------------------------------------------------------------------------------------------
# Loading steps
# ---------------------------------------------------------------------------------------------------------------


def _upsert_sql(table, columns, key_column, returning):
    cols = ", ".join(columns)
    updates = ", ".join(f"{c} = EXCLUDED.{c}" for c in columns if c != key_column)
    return f"INSERT INTO {table} ({cols}) VALUES %s ON CONFLICT ({key_column}) DO UPDATE SET {updates} RETURNING {returning}"


def load_data_sources(mongo, W, P, R, timer):
    started = time.time()
    rows, seen = [], set()
    n = 0
    for doc in _stream(mongo.topic_data_sources, {}):
        n += 1
        try:
            row = map_data_source(doc, P)
        except Exception as e:  # noqa: BLE001 - one bad document must not stop the run
            P.add("topic_data_source", doc.get("_id"), "document_error", repr(e))
            continue
        if row is None:
            continue
        if row["slug"] in seen:
            P.add("topic_data_source", row["slug"], "duplicate_slug", "second document skipped")
            continue
        seen.add(row["slug"])
        rows.append(row)
    cols = ["slug", "display_name_en", "display_name_he", "url", "description"]
    out = W.values(
        _upsert_sql("topic_data_source", cols, "slug", "slug, topic_data_source_id"),
        [tuple(r[c] for c in cols) for r in rows],
        fetch=True,
    )
    ids = dict(out) if out else {r["slug"]: -(i + 1) for i, r in enumerate(rows)}
    if W.dry and W.cur is not None:
        ids.update(dict(W.read("SELECT slug, topic_data_source_id FROM topic_data_source")))
    R.mongo_counts["topic_data_source"], R.mapped_counts["topic_data_source"] = n, len(rows)
    timer.stage("data_sources", started)
    timer.progress(f"data sources: {len(rows)} of {n}")
    return ids


def load_topics(mongo, W, P, R, timer, idmap):
    started = time.time()
    # pass 1: slugs and old slugs, so that links can use the fallback and duplicates are seen before writing
    for doc in _stream(mongo.topics, {"alt_ids._old_slug": {"$exists": True}}, {"slug": 1, "alt_ids._old_slug": 1}):
        old = (doc.get("alt_ids") or {}).get("_old_slug")
        if isinstance(old, str) and isinstance(doc.get("slug"), str):
            idmap.add_old_slug(old, doc["slug"])
    existing = dict(W.read("SELECT slug, topic_id FROM django_topics_topic")) if W.cur is not None else {}
    next_virtual = max(existing.values(), default=0) + 1
    seen, n, mapped = set(), 0, 0
    counts = Counter()
    stream = _stream(mongo.topics, {})
    for batch in _batches(stream):
        items = []
        for doc in batch:
            n += 1
            try:
                m = map_topic(doc, P)
            except Exception as e:  # noqa: BLE001
                P.add("topic", doc.get("slug", doc.get("_id")), "document_error", repr(e))
                continue
            if m is None:
                continue
            if m["slug"] in seen:
                P.add("topic", m["slug"], "duplicate_slug", "second topic document skipped")
                continue
            seen.add(m["slug"])
            items.append(m)
        if not items:
            continue
        mapped += len(items)
        sql = _upsert_sql("django_topics_topic", TOPIC_COLUMNS, "slug", "slug, topic_id")
        rows = [
            tuple(_json(i["topic"][c]) if c in JSON_TOPIC_COLUMNS else i["topic"][c] for c in TOPIC_COLUMNS)
            for i in items
        ]
        out = W.values(sql, rows, fetch=True)
        if W.dry:
            out = []
            for i in items:
                tid = existing.get(i["slug"])
                if tid is None:
                    tid, next_virtual = next_virtual, next_virtual + 1
                out.append((i["slug"], tid))
        idmap.slug_to_id.update(dict(out))
        ids = [idmap.slug_to_id[i["slug"]] for i in items]
        for table in ("topic_title", "topic_alt_id", "person_topic"):
            W.execute(f"DELETE FROM {table} WHERE topic_id = ANY(%s)", (ids,))
        titles = [(idmap.slug_to_id[i["slug"]], *[t[c] for c in TITLE_COLUMNS]) for i in items for t in i["titles"]]
        W.values(f"INSERT INTO topic_title (topic_id, {', '.join(TITLE_COLUMNS)}) VALUES %s", titles)
        alts = [(idmap.slug_to_id[i["slug"]], a["scheme"], a["value"]) for i in items for a in i["alt_ids"]]
        W.values("INSERT INTO topic_alt_id (topic_id, scheme, value) VALUES %s", alts)
        people = [
            (
                idmap.slug_to_id[i["slug"]],
                *[_json(i["person"][c]) if c == "property_sources" else i["person"][c] for c in PERSON_COLUMNS],
            )
            for i in items
            if i["person"] is not None
        ]
        W.values(f"INSERT INTO person_topic (topic_id, {', '.join(PERSON_COLUMNS)}) VALUES %s", people)
        links = [e for i in items for e in i["ext_links"]]
        counts["topic_title"] += len(titles)
        counts["topic_alt_id"] += len(alts)
        counts["person_topic"] += len(people)
        counts["topic.external_links (entries)"] += len(links)
        if (n // BATCH) % 5 == 0:
            timer.progress(f"topics: {n} read, {mapped} mapped")
    R.mongo_counts["django_topics_topic"], R.mapped_counts["django_topics_topic"] = n, mapped
    for table, c in counts.items():
        R.mapped_counts[table] = c
    # topics that exist in Postgres but not in Mongo are never deleted here
    for slug in existing:
        if slug not in seen:
            P.add("topic", slug, "pg_topic_not_in_mongo", "left untouched")
    timer.stage("topics", started)


def load_link_types(mongo, W, P, R, timer, idmap):
    started = time.time()
    rows, scopes, seen_slug, seen_inverse = [], [], set(), set()
    n = 0
    for doc in _stream(mongo.topic_link_types, {}):
        n += 1
        try:
            m = map_link_type(doc, P)
        except Exception as e:  # noqa: BLE001
            P.add("topic_link_type", doc.get("slug", doc.get("_id")), "document_error", repr(e))
            continue
        if m is None:
            continue
        row, scope = m
        if row["slug"] in seen_slug or row["inverse_slug"] in seen_inverse:
            P.add(
                "topic_link_type",
                row["slug"],
                "duplicate_slug",
                "second link type with this slug or inverse slug skipped",
            )
            continue
        seen_slug.add(row["slug"])
        seen_inverse.add(row["inverse_slug"])
        rows.append(row)
        scopes.append((row["slug"], scope))
    # the scope is a jsonb column (owner ruling 2026-11-26): {from: [topic slug], to: [topic slug]} as in Mongo;
    # slugs that are not topics are kept as written and reported
    n_scope = 0
    by_slug = {r["slug"]: r for r in rows}
    for type_slug, scope in scopes:
        value = {}
        for side, topic_slug in scope:
            value.setdefault(side, []).append(topic_slug)
            n_scope += 1
            if topic_slug not in idmap.slug_to_id:
                P.add("topic_link_type", type_slug, "scope_topic_missing", f"{side}: {topic_slug} is not a topic")
        by_slug[type_slug]["scope"] = value or None
    sql = _upsert_sql("topic_link_type", LINK_TYPE_COLUMNS, "slug", "slug, topic_link_type_id")
    out = W.values(
        sql,
        [tuple(_json(r[c]) if c in ("alt_ids", "scope") else r[c] for c in LINK_TYPE_COLUMNS) for r in rows],
        fetch=True,
    )
    ids = dict(out) if out else {r["slug"]: -(i + 1) for i, r in enumerate(rows)}
    if W.dry and W.cur is not None:
        ids.update(dict(W.read("SELECT slug, topic_link_type_id FROM topic_link_type")))
    R.mongo_counts["topic_link_type"], R.mapped_counts["topic_link_type"] = n, len(rows)
    R.mapped_counts["topic_link_type.scope (entries)"] = n_scope
    timer.stage("link_types", started)
    timer.progress(f"link types: {len(rows)} of {n}, {n_scope} scope entries")
    return ids


def load_topic_links(mongo, W, P, R, timer, idmap, link_types, data_sources):
    started = time.time()
    W.execute("DELETE FROM topic_link")
    cols = [
        "from_topic_id", "to_topic_id", "topic_link_type_id", "topic_data_source_id", "generated_by",
        "is_judgement_call", "ranking_scores",
    ]  # fmt: skip
    n = mapped = 0
    for batch in _batches(_stream(mongo.topic_links, {"class": {"$ne": "refTopic"}})):
        rows = []
        for doc in batch:
            if doc.get("class") != "intraTopic":
                P.add(
                    "topic_link",
                    doc.get("_id"),
                    "unknown_link_class",
                    f"class = {_short(doc.get('class'), 60)}; not migrated",
                )
                continue
            n += 1
            try:
                row = map_topic_link(doc, idmap, link_types, data_sources, P)
            except Exception as e:  # noqa: BLE001
                P.add("topic_link", doc.get("_id"), "document_error", repr(e))
                continue
            if row is not None:
                rows.append(tuple(_json(row[c]) if c == "ranking_scores" else row[c] for c in cols))
        mapped += len(rows)
        W.values(f"INSERT INTO topic_link ({', '.join(cols)}) VALUES %s", rows)
        if (n // BATCH) % 5 == 0:
            timer.progress(f"topic links: {n} read, {mapped} mapped")
    R.mongo_counts["topic_link"], R.mapped_counts["topic_link"] = n, mapped
    timer.stage("topic_links", started)


def _ensure_pools(W, names):
    W.values(
        "INSERT INTO django_topics_topicpool (name) VALUES %s ON CONFLICT (name) DO NOTHING", [(n,) for n in names]
    )
    pools = dict(W.read("SELECT name, id FROM django_topics_topicpool")) if W.cur is not None else {}
    for i, name in enumerate(names):
        pools.setdefault(name, -(i + 1))
    return pools


def derive_link_pools(mongo, W, P, R, timer, idmap):
    """Additive: adds the `library` / `sheets` memberships that `Topic.update_after_link_change` would have made,
    from the ref-topic links (distinct toTopic per is_sheet). Never removes a membership."""
    started = time.time()
    pools = _ensure_pools(W, POOL_NAMES)
    wanted = defaultdict(set)
    pairs = mongo.topic_links.aggregate(
        [{"$match": {"class": "refTopic"}}, {"$group": {"_id": {"t": "$toTopic", "s": "$is_sheet"}}}], allowDiskUse=True
    )
    for g in pairs:
        slug, is_sheet = g["_id"].get("t"), g["_id"].get("s")
        if not isinstance(is_sheet, bool):
            P.add("pool", slug, "ref_link_is_sheet_not_bool", f"is_sheet = {_short(is_sheet, 40)}; ignored for pools")
            continue
        wanted["sheets" if is_sheet else "library"].add(slug)
    rows = set()
    for pool, slugs in wanted.items():
        for slug in slugs:
            topic_id = idmap.slug_to_id.get(slug)
            if topic_id is None:
                P.add(
                    "pool", slug, "pool_topic_missing", f"{pool}: ref-topic links point at a slug that is not a topic"
                )
                continue
            rows.add((topic_id, pools[pool]))
    W.values(
        "INSERT INTO django_topics_topic_pools (topic_id, topicpool_id) VALUES %s ON CONFLICT (topic_id, topicpool_id) DO NOTHING",
        sorted(rows),
    )
    R.mapped_counts["django_topics_topic_pools (derived)"] = len(rows)
    timer.stage("derive_pools", started)
    timer.progress(f"derived pool memberships: {len(rows)}")


def load_local_django_tables(local, W, P, R, timer, idmap):
    """Separate, explicitly selected step: copies pool membership, topic-of-the-day and seasonal-topic rows of the
    default database (slug keyed) into the text model tables. Additive only."""
    started = time.time()
    cur = local.cursor()

    def fetch(sql, what):
        try:
            cur.execute(sql)
            return cur.fetchall()
        except Exception as e:  # noqa: BLE001
            P.add("local_django_topics", what, "local_table_unreadable", repr(e))
            return []

    pool_names = [r[0] for r in fetch("SELECT name FROM django_topics_topicpool", "topicpool")]
    pools = _ensure_pools(W, sorted(set(POOL_NAMES) | set(pool_names)))
    members = fetch(
        "SELECT t.topic_id, p.name FROM django_topics_topic_pools t JOIN django_topics_topicpool p ON p.id = t.topicpool_id",
        "topic_pools",
    )
    mrows = set()
    for slug, pool in members:
        tid = idmap.slug_to_id.get(slug)
        if tid is None:
            P.add("local_django_topics", slug, "local_topic_missing", f"pool {pool}: slug is not a topic; row skipped")
            continue
        mrows.add((tid, pools[pool]))
    W.values(
        "INSERT INTO django_topics_topic_pools (topic_id, topicpool_id) VALUES %s ON CONFLICT (topic_id, topicpool_id) DO NOTHING",
        sorted(mrows),
    )
    totd, rows = fetch("SELECT topic_id, start_date, lang FROM django_topics_topicoftheday", "topicoftheday"), []
    for slug, start, lang in totd:
        tid = idmap.slug_to_id.get(slug)
        if tid is None:
            P.add("local_django_topics", slug, "local_topic_missing", "topic of the day row skipped")
            continue
        rows.append((tid, start, lang))
    W.values(
        "INSERT INTO django_topics_topicoftheday (topic_id, start_date, lang) VALUES %s ON CONFLICT (topic_id, start_date, lang) DO NOTHING",
        rows,
    )
    seasonal_cols = [
        "topic_id", "secondary_topic_id", "start_date", "display_start_date_israel", "display_end_date_israel",
        "display_start_date_diaspora", "display_end_date_diaspora", "display_date_prefix", "display_date_suffix", "lang",
    ]  # fmt: skip
    srows = []
    for r in fetch(f"SELECT {', '.join(seasonal_cols)} FROM django_topics_seasonaltopic", "seasonaltopic"):
        r = list(r)
        tid = idmap.slug_to_id.get(r[0])
        secondary = idmap.slug_to_id.get(r[1]) if r[1] else None
        if tid is None or (r[1] and secondary is None):
            P.add("local_django_topics", r[0], "local_topic_missing", f"seasonal topic row skipped (secondary {r[1]})")
            continue
        r[0], r[1] = tid, secondary
        srows.append(tuple(r))
    W.values(
        f"INSERT INTO django_topics_seasonaltopic ({', '.join(seasonal_cols)}) VALUES %s ON CONFLICT (topic_id, start_date, lang) DO NOTHING",
        srows,
    )
    R.mongo_counts["local sqlite pool members"] = len(members)
    R.mapped_counts["django_topics_topic_pools (local)"] = len(mrows)
    R.mongo_counts["local sqlite topic of the day"] = len(totd)
    R.mapped_counts["django_topics_topicoftheday (local)"] = len(rows)
    R.mapped_counts["django_topics_seasonaltopic (local)"] = len(srows)
    timer.stage("local_django_tables", started)
    timer.progress(f"local django tables: {len(mrows)} members, {len(rows)} topic of the day, {len(srows)} seasonal")


def load_topics_domain(mongo, pg, local=None, validate_only=False, derive_pools=True, log=print):
    """Runs the whole domain. `mongo` is a pymongo database, `pg` a psycopg2 connection (None is allowed only with
    validate_only), `local` a DB-API connection to the default (SQLite) database to run the explicit local step.
    Does not commit."""
    if pg is None and not validate_only:
        msg = "a Postgres connection is required unless validate_only"
        raise ValueError(msg)
    P = Problems()
    R = Result(problems=P, validate_only=validate_only)
    timer = Timer(log)
    cur = pg.cursor() if pg is not None else None
    W = Writer(cur, validate_only)
    idmap = TopicIdMap()
    if not validate_only:
        ensure_problem_table(cur)
    data_sources = load_data_sources(mongo, W, P, R, timer)
    load_topics(mongo, W, P, R, timer, idmap)
    link_types = load_link_types(mongo, W, P, R, timer, idmap)
    load_topic_links(mongo, W, P, R, timer, idmap, link_types, data_sources)
    R.mongo_counts["ref_topic_link (loaded by domain ref_topic_links)"] = mongo.topic_links.count_documents(
        {"class": "refTopic"}
    )
    if derive_pools:
        derive_link_pools(mongo, W, P, R, timer, idmap)
    if local is not None:
        load_local_django_tables(local, W, P, R, timer, idmap)
    if not validate_only:
        for table in TABLES:
            cur.execute(f"SELECT count(*) FROM {table}")
            R.pg_counts[table] = cur.fetchone()[0]
        flush_problems(cur, P)
    R.timings = dict(timer.stages)
    R.timings["total"] = time.time() - timer.start
    return R


def load(ctx):
    """Framework entry point: `ctx.mongo` is the Mongo database, `ctx.pg` a psycopg2 connection. The caller commits."""
    return load_topics_domain(ctx.mongo, ctx.pg)


# ---------------------------------------------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------------------------------------------


def render_report(R):
    lines = ["# Topics loader: load report", ""]
    lines.append(f"Mode: {'validate-only (nothing written)' if R.validate_only else 'load'}.")
    lines += [
        "",
        "## Counts: Mongo vs Postgres",
        "",
        "| Table / source | Mongo documents read | Rows mapped by loader | Rows in Postgres after load |",
        "|---|---|---|---|",
    ]
    names = list(dict.fromkeys([*TABLES, *R.mongo_counts, *R.mapped_counts]))
    for name in names:
        base = name.split(" (")[0]
        pg = R.pg_counts.get(name, "")
        lines.append(
            f"| {name} | {R.mongo_counts.get(name, '')} | {R.mapped_counts.get(name, '')} | {pg if base == name else ''} |"
        )
    lines += ["", "## Problems by code", ""]
    if not R.problems.counts:
        lines.append("None.")
    else:
        lines += ["| Code | Count | Examples (entity, key, detail) |", "|---|---|---|"]
        for code, count in R.problems.counts.most_common():
            ex = "<br>".join(f"{e} / {k} / {d}".replace("|", "\\|") for e, k, d in R.problems.examples[code])
            lines.append(f"| `{code}` | {count} | {ex} |")
        capped = [c for c, n in R.problems.counts.items() if n > R.problems.row_cap]
        if capped:
            lines += [
                "",
                f"Stored rows in `text_model_migration.problem` are capped at {R.problems.row_cap} per code; counts above are exact. Capped: {', '.join(capped)}.",
            ]
    lines += ["", "## Timings (seconds)", "", "| Stage | Seconds |", "|---|---|"]
    lines += [f"| {k} | {v:.1f} |" for k, v in R.timings.items()]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------------------------------------------
# Runner:  python -m text_model.migration.topics [--validate-only] [--from-local-sqlite] [--report PATH]
# ---------------------------------------------------------------------------------------------------------------


def run(argv=None):
    parser = argparse.ArgumentParser(description="Load the topics domain from Mongo into the text_model database.")
    parser.add_argument("--validate-only", action="store_true", help="run all transforms and checks, write nothing")
    parser.add_argument("--no-derive-pools", action="store_true", help="skip adding library/sheets pool memberships")
    parser.add_argument(
        "--from-local-sqlite",
        action="store_true",
        help="also copy pools / topic of the day / seasonal topics from the default (SQLite) database; local builds only",
    )
    parser.add_argument("--report", help="write the markdown report to this path")
    args = parser.parse_args(argv)

    import django

    django.setup()
    from django.db import connections, transaction

    from sefaria.system.database import db as mongo

    local = None
    if args.from_local_sqlite:
        default = connections["default"]
        if default.vendor != "sqlite":
            parser.error("--from-local-sqlite needs the default database to be SQLite")
        default.ensure_connection()
        local = default.connection
    connection = connections["text_model"]
    connection.ensure_connection()
    if args.validate_only:
        result = load_topics_domain(mongo, connection.connection, local, True, not args.no_derive_pools)
    else:
        with transaction.atomic(using="text_model"):
            result = load_topics_domain(mongo, connection.connection, local, False, not args.no_derive_pools)
    report = render_report(result)
    print(report)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(report)
    return 0


# ---------------------------------------------------------------------------------------------------------------
# Items that need ref resolution: implemented in `ref_topic_links.py` (domain `ref_topic_links`)
# ---------------------------------------------------------------------------------------------------------------
#
# Run them after this domain and after works, structures, texts and refnodes:
#
#     manage.py load_text_model --domain ref_topic_links
#
# * ref_topic_link, resource_target rows and charLevelData offsets: ref_topic_links.load_link_batch
# * ref_topic_link_description:                                     ref_topic_links.load_link_batch (same unit)
# * django_topics_topic.parasha_anchor_id (71 topics):              ref_topic_links.load_parasha_anchors
# * work_author:                                                    ref_topic_links.load_work_author
# * topic_stat (Topic.recount_sources, mentions excluded):          ref_topic_links.load_topic_stat
#
# They use the slug map in the database (`SELECT slug, topic_id FROM django_topics_topic` plus the `_old_slug` alt ids,
# i.e. `TopicIdMap` filled by `ref_topic_links.Lookups`), so they do not depend on this module's in-memory state.


if __name__ == "__main__":
    sys.exit(run())
