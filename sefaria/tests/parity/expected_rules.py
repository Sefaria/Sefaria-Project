"""
Rule-based expected differences (owner rulings of 2026-11-27): each rule names one field (or one kind of list), the
exact pair of forms it accepts, and why. A rule never accepts anything outside its field; the comparison of
everything else is unchanged. `apply_rules` walks the recorded and the new value in parallel, replaces every accepted
new value by the recorded one, and returns how many values each rule accepted (also appended, as one JSON line per
case, to the file named by SEFARIA_PARITY_RULE_LOG, so a run's totals can be reported).

The per-value entries of `expected_differences.EXPECTED_DIFFERENCES` are applied first; rules after.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import dataclass

_MISSING = object()


@dataclass(frozen=True)
class Rule:
    name: str
    field: str
    forms: str
    reason: str


RULES = {
    r.name: r
    for r in (
        Rule(
            "topic_pools_added_after_recording",
            "`pools` of a topic answer (`/api/v2/topics/<slug>`)",
            "absent in the recording -> present in the answer",
            "The snapshots were recorded on the master of 2026-11-22; the reader-next branch this tree forks from "
            "adds `pools` to the topic answer (sefaria/helper/topic.py: `response['pools'] = topic_obj.get_pools()`, "
            "read from the Django topic pool tables, which are not part of the text model). Only the added key on a "
            "topic document (one with `slug` and `primaryTitle`) is accepted.",
        ),
        Rule(
            "alt_ref_same_text",
            "alt-structure leaf `wholeRef` and `refs` items (ArrayMapNode)",
            "recorded ref string -> exactly Ref(recorded).normal()",
            "complete-model.md Decided 52: an entry stores its target node and written addresses, not its text, and "
            "the face formats them in normal form. A recorded string in another spelling of the same Ref (a range "
            "end repeating its section, 'Genesis 2:4-2:19'; an alternative title, 'Psalm 119:1-96'; a stray comma "
            "or trailing space) comes back as that Ref's normal form. Nothing else is accepted: not another level, "
            "not another range covering the same text.",
        ),
        Rule(
            "empty_vs_missing",
            "base_text_mapping, era, authors, isSegmentLevelDiburHamatchil, includeSections, match_templates, alt "
            "leaf refs ([] or ''), nodeType, title primary",
            "null / '' / false / [] / absent / the class name, as listed in EMPTY_FORMS",
            "Ruling 6: the clients (web, mobile, Reader Next) read these fields in ways that do not distinguish the "
            "two forms, or the distinguishing combination does not occur in the data (includeSections false only "
            "on leaves without refs).",
        ),
        Rule(
            "include_sections_string_true",
            "alt leaf includeSections",
            "'true' -> true",
            "Ruling 6 / complete-model.md section 10: coerced to boolean; every reader tests truthiness.",
        ),
        Rule(
            "order_second_element",
            "index `order`",
            "[x, y] -> [x]",
            "Ruling 6 / complete-model.md section 2: order[1] is not migrated; nothing reads it.",
        ),
        Rule(
            "default_struct_names_no_structure",
            "index `default_struct`",
            "a name with no such alt structure -> absent",
            "Ruling 7 / complete-model.md section 10 (null and report, 4 works): every client checks the name "
            "against the alt structures, which these works have, so both forms give the default view.",
        ),
        Rule(
            "check_first_taanit",
            "schema `checkFirst` of Taanit",
            "{'en': 'Mishnah Taanit'} -> {'en': \"Mishnah Ta'anit\"}",
            "Ruling 7 / complete-model.md sections 3 and 10: a foreign key to the work; the recorded behaviour fix.",
        ),
        Rule(
            "referenceable_sections_beyond_depth",
            "jagged-array node `referenceableSections`",
            "trailing entries beyond `depth` (all true) -> dropped",
            "Ruling 7 / complete-model.md section 3: NODE_LEVEL holds one row per level; the 70 trailing `true` "
            "entries change no reader's result (the linker loop stops at the first true).",
        ),
        Rule(
            "toc_sibling_tie_order",
            "table-of-contents `contents` lists; the virtual-book list",
            "siblings whose sort keys tie, in another order",
            "Ruling 5: Mongo's storage order breaks those ties and is not stored; Postgres breaks them by a derived "
            "key. Only the order inside a tie group may differ.",
        ),
        Rule(
            "title_list_any_order",
            "the `books` list of GET /api/index/titles",
            "the same titles, each as often, in any order",
            "Ruling 5 extended (Decided 52): the plain title list has no meaningful order (it is the library's title "
            "map in document order); its contents must be identical.",
        ),
        Rule(
            "version_order_tie",
            "anything that depends on the order of a work's versions (version lists, the default version, merged "
            "text and its sources)",
            "the value the backend gives when versions tying on priority are ordered by their Mongo id instead of "
            "the decided order (recomputed by the harness, text_model.repository.versions.mongo_tie_order)",
            "complete-model.md 4.1 'Version order' (Decided): versions are ordered by priority, then the primary "
            "edition, then the edition title; Mongo's `_id` tie-break is not conserved. The harness recomputes a "
            "failing case on Postgres with ties broken by the Mongo id (EDITION_WORK.public_id) and accepts it only "
            "if that reproduces the snapshot exactly, so the difference is the tie-break and nothing else.",
        ),
        Rule(
            "version_blank_not_stored",
            "version metadata fields in a version document (a dict with `versionTitle` and `actualLanguage`)",
            "'' or null -> absent",
            "complete-model.md 4.1 and Decided 49: edition values and per-work overrides store no blank value (the "
            "loader canonicalises blank, `''` and null, to 'no value'), so a version whose field was blank in Mongo "
            "has no such field. Readers that use `getattr(v, field, '')` see no difference.",
        ),
        Rule(
            "edition_value_spelling",
            "edition-level version fields (versionSource, heversionSource, purchaseInformationURL / Image: URLs; "
            "versionTitleInHebrew, shortVersionTitle(InHebrew), license, versionNotes(InHebrew): text)",
            "a value equal to the recorded one after the loader's canonicalisation (URLs: scheme, `www.`, trailing "
            "slash, percent-encoding, case; text: HTML escaping, NFKC, whitespace, case)",
            "complete-model.md Decided 49 ('Edition values'): an edition holds the value shared by most of its works, "
            "compared after noise normalisation, in its most common spelling; a work whose value is the same after "
            "normalisation carries no override, so it shows the edition's spelling. The 516 source-URL spelling "
            "normalisations are owner-accepted; the text-field ones follow the same loader rule (open question).",
        ),
        Rule(
            "translations_tie_order",
            "the per-category lists of GET /api/texts/translations/<lang>",
            "the same items, reordered only among items with an equal recorded `order`",
            "The listing sorts by index `order` (its second element is not stored: Ruling 6) and version priority; "
            "MongoDB breaks ties by the aggregation's storage order, Postgres by title (a fixed order).",
        ),
        Rule(
            "download_json_field_order",
            "the body of /download/version/<...>.json",
            "the same JSON document (after the other rules) with its fields in another order",
            "The download dumps the stored document in its stored field order; a MongoDB document's field order is "
            "the order the fields were first written, which is not data and is not kept; Postgres writes them in a "
            "fixed order.",
        ),
        Rule(
            "version_metadata_normal_form",
            "the metadata hash of a version in the library-wide fingerprints",
            "equal once both sides are in `version_meta_normal_form` (the three version-metadata rules above and "
            "below applied to the whole document)",
            "The fingerprint hashes the metadata, so the field rules cannot see inside it: it also records the hash "
            "of the normal form, and a difference is accepted only when those are equal.",
        ),
        Rule(
            "german_mishnah_translation_url",
            "versionSource of the German Mishnah version ('Mischnajot mit deutscher Übersetzung...')",
            "the recorded URL -> https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung",
            "complete-model.md Decided 49 (German Mishnah): all 63 translation tractates carry the talmud.de URL, a "
            "deliberate change of the 11 that cited the NLI record (`GERMAN_MISHNAH_RULE`, text_model/migration/"
            "editions.py).",
        ),
        Rule(
            "expected_dash_dh_rendered_bold",
            "text of the dash-form dibbur hamatchil strings split in bucket D (also inside hashes and digests)",
            "MongoDB's `text - body` -> `<b>text</b> - body` (proved by the recompute oracle, sefaria/tests/parity/"
            "oracles.py)",
            "complete-model.md Decided 50 (owner ruling E, 'experiment, may be revised'): the dash form is split and the "
            "dibbur hamatchil renders bold like every other; the round-trip check's named rule of the same name.",
        ),
        Rule(
            "empty_placeholders_not_stored",
            "text arrays (lists of strings, nested): the text of a version, of a merged version and its `sources`; "
            "and what the version state derives from them (availability counts, section and segment refs), in the "
            "library-wide fingerprints",
            "trailing empty positions ('' / whitespace-only / []) dropped, whitespace-only strings read as ''; for "
            "the state: equal to the state recomputed from the MongoDB text with each version's placeholders dropped",
            "complete-model.md 4.1 'Not migrated': empty placeholders in `chapter` (1.1 million empty lists, 82,596 "
            "empty strings, 2,939 whitespace-only strings) are not stored, so an array is as long as its last "
            "position with text; gaps inside it are padded exactly as Mongo pads them. MongoDB's version state "
            "counts a placeholder position (as 0) and a whitespace-only string (as text).",
        ),
        Rule(
            "availability_stale_stored_state",
            "the version state (availability counts, first section, link count) and what is derived from it",
            "the value MongoDB's own code computes now from MongoDB's text (recorded next to the stored value in the "
            "library-wide fingerprints)",
            "complete-model.md section 7: `vstate` is not migrated, availability is computed from the text. MongoDB's "
            "stored state is updated only when a text is saved through the tracker or refreshed, so it is out of "
            "date for some works (it omits segments that have text); Postgres serves what the text holds. Classified "
            "per work in reports/availability_check.md.",
        ),
        Rule(
            "completion_tie_order",
            "`completion_objects` and `completions` of GET /api/name/<name>",
            "the same list except that items tying under the autocompleter's own sort key come in another order, and, "
            "where the limit cuts a tie group, other members of that group",
            "Ruling 5 extended (Decided 52): equal-key completions come in the order the library's titles were "
            "added, i.e. document order. The key is recomputed on the backend under test (`_CompletionKey`): a "
            "continuation of the input is keyed by its normalized title, primary flag, type and order; any other "
            "completion by its n-gram score for the input. Every position must hold an item with the recorded "
            "item's key, and every tie group but a final one cut by the limit must hold the same items.",
        ),
        Rule(
            "links_count_decided_differences",
            "a work's link count in the library-wide fingerprints (`linksCount`, the links recount `links_count`)",
            "MongoDB's count - Postgres's count == dropped + mongo_only - pg_only of the work in "
            "expected_link_counts.json (scripts/relational_text_model/link_count_expectations.py)",
            "The links domain on Postgres (complete-model.md section 5): links not loaded by ruling (`dropped`, the "
            "problem log), and loaded links that MongoDB finds through stored `expandedRefs` that miss or exceed the "
            "segments their ends cover (`mongo_only` / `pg_only`, reports/links_expanded_refs.md). The per-link rules "
            "are those of the links oracle (sefaria/tests/parity/link_oracle.py); a count can only be checked by "
            "those numbers.",
        ),
    )
}

# field -> (recorded forms accepted, new forms accepted); _MISSING is "no such key"
EMPTY_FORMS = {
    "base_text_mapping": ((None, ""), (_MISSING,)),
    "era": ((None,), (_MISSING,)),
    "authors": ((_MISSING, ()), (_MISSING, ())),
    "isSegmentLevelDiburHamatchil": ((False,), (_MISSING,)),
    "includeSections": ((False,), (_MISSING,)),
    "match_templates": (((),), (_MISSING,)),
    "primary": ((False,), (_MISSING,)),
}
NODE_TYPE_DEFAULTS = ("SchemaNode", "AltStructNode")


def _norm(value):
    return tuple(value) if isinstance(value, list) and not value else value


def _form_in(value, forms):
    return any((value is _MISSING and f is _MISSING) or (f is not _MISSING and _norm(value) == f) for f in forms)


class _RefEquality:
    """Ref string -> its normal form (Sefaria's parser on the backend under test; cached per process)."""

    cache: dict = {}

    @classmethod
    def normal(cls, tref):
        if tref not in cls.cache:
            try:
                from sefaria.model.text import Ref

                cls.cache[tref] = Ref(tref).normal()
            except Exception:  # noqa: BLE001 -- an unparseable ref is simply not equal to anything
                cls.cache[tref] = None
        return cls.cache[tref]

    @classmethod
    def same(cls, recorded, new) -> bool:
        """`new` is exactly the normal form of the Ref `recorded` names."""
        return isinstance(recorded, str) and isinstance(new, str) and new == cls.normal(recorded) is not None


def _toc_key(item, by_base):
    if by_base:
        return ("b", item.get("base_text_order"))
    if "order" in item and isinstance(item["order"], (int, float)):
        return ("o", item["order"] < 0, item["order"])
    return ("t", item.get("title") or item.get("category"))


def _identity(item):
    return item.get("title") or item.get("category") or item.get("slug")


def _toc_reorder(rec: list, act: list) -> bool:
    if len(rec) != len(act) or not all(isinstance(x, dict) and _identity(x) for x in rec + act):
        return False
    if [_identity(x) for x in rec] == [_identity(x) for x in act]:
        return False
    by_base = all("base_text_order" in x for x in rec)
    rec_keys = [_toc_key(x, by_base) for x in rec]
    act_by_id = {_identity(x): x for x in act}
    if set(act_by_id) != {_identity(x) for x in rec} or len(act_by_id) != len(act):
        return False
    # the recorded list in groups of equal keys; the new list must hold the same identities in every group
    i = 0
    while i < len(rec):
        j = i
        while j < len(rec) and rec_keys[j] == rec_keys[i]:
            j += 1
        if {_identity(x) for x in rec[i:j]} != {_identity(x) for x in act[i:j]}:
            return False
        i = j
    act[:] = [act_by_id[_identity(x)] for x in rec]
    return True


def _leaf_rules(rec: dict, act: dict, counts: Counter):
    if rec.get("wholeRef") != act.get("wholeRef") and _RefEquality.same(rec.get("wholeRef"), act.get("wholeRef")):
        act["wholeRef"] = rec["wholeRef"]
        counts["alt_ref_same_text"] += 1
    r, a = rec.get("ref"), act.get("ref")  # the probe of `leaf.ref()`: Ref(wholeRef).normal()
    if isinstance(r, dict) and isinstance(a, dict) and set(r) == set(a) == {"$ref"} and r != a:
        if _RefEquality.same(r["$ref"], a["$ref"]):
            act["ref"] = r
            counts["alt_ref_same_text"] += 1
    r, a = rec.get("refs"), act.get("refs")
    if isinstance(r, list) and isinstance(a, list) and len(r) == len(a):
        for i, (x, y) in enumerate(zip(r, a)):
            if x != y and _RefEquality.same(x, y):
                a[i] = x
                counts["alt_ref_same_text"] += 1
    if rec.get("refs", _MISSING) in ([], "") and act.get("refs") is None:
        act["refs"] = rec["refs"]
        counts["empty_vs_missing"] += 1
    if rec.get("includeSections") == "true" and act.get("includeSections") is True:
        act["includeSections"] = "true"
        counts["include_sections_string_true"] += 1


def _dict_rules(rec: dict, act: dict, counts: Counter):
    if "wholeRef" in rec and "wholeRef" in act:  # an alt-structure leaf (only ArrayMapNode has wholeRef)
        _leaf_rules(rec, act, counts)
    for key, (rec_forms, act_forms) in EMPTY_FORMS.items():
        rv, av = rec.get(key, _MISSING), act.get(key, _MISSING)
        if rv is _MISSING and av is _MISSING:
            continue
        if _norm(rv) != _norm(av) and _form_in(rv, rec_forms) and _form_in(av, act_forms):
            if key == "primary" and not ("lang" in rec and "text" in rec):
                continue
            if rv is _MISSING:
                del act[key]
            else:
                act[key] = rv
            counts["empty_vs_missing"] += 1
    if "pools" not in rec and "pools" in act and "slug" in rec and "primaryTitle" in rec:
        del act["pools"]
        counts["topic_pools_added_after_recording"] += 1
    if "nodeType" not in rec and act.get("nodeType") in NODE_TYPE_DEFAULTS:
        del act["nodeType"]
        counts["empty_vs_missing"] += 1
    ro, ao = rec.get("order"), act.get("order")
    if isinstance(ro, list) and isinstance(ao, list) and len(ro) == 2 and ao == ro[:1]:
        act["order"] = ro
        counts["order_second_element"] += 1
    ds = rec.get("default_struct")
    if isinstance(ds, str) and "default_struct" not in act and ds not in (rec.get("alt_structs") or {}):
        act["default_struct"] = ds
        counts["default_struct_names_no_structure"] += 1
    rc, ac = rec.get("checkFirst"), act.get("checkFirst")
    if (
        isinstance(rc, dict)
        and isinstance(ac, dict)
        and rc.get("en") == "Mishnah Taanit"
        and ac.get("en") == "Mishnah Ta'anit"
        and rc.get("he") == ac.get("he")
    ):
        act["checkFirst"] = rc
        counts["check_first_taanit"] += 1
    rr, ar, depth = rec.get("referenceableSections"), act.get("referenceableSections"), rec.get("depth")
    if (
        isinstance(rr, list)
        and isinstance(ar, list)
        and isinstance(depth, int)
        and len(ar) == depth < len(rr)
        and rr[:depth] == ar
        and all(x is True for x in rr[depth:])
    ):
        act["referenceableSections"] = rr
        counts["referenceable_sections_beyond_depth"] += 1


VIRTUAL_BOOK_KEYS = ("virtual_books", "virtualBooks")

# Version fields whose blank value ('' or null) is not stored (complete-model.md 4.1, Decided 49)
VERSION_BLANK_FIELDS = (
    "versionTitleInHebrew",
    "shortVersionTitle",
    "shortVersionTitleInHebrew",
    "license",
    "versionSource",
    "heversionSource",
    "purchaseInformationURL",
    "purchaseInformationImage",
    "versionNotes",
    "versionNotesInHebrew",
    "digitizedBySefaria",
    "status",
)


def version_meta_normal_form(doc: dict) -> dict:
    """A version document as the version-metadata rules see it (`version_blank_not_stored`,
    `edition_value_spelling`, `german_mishnah_translation_url`): blank fields dropped, edition-level values in the
    loader's canonical form, the German Mishnah source URL replaced by a marker. Used by the library fingerprints."""
    from text_model.migration.editions import canon_text, canon_url

    out = {}
    for k, v in doc.items():
        if k in VERSION_BLANK_FIELDS and v in ("", None):
            continue
        if isinstance(v, str) and k in EDITION_URL_FIELDS:
            v = canon_url(v)
        elif isinstance(v, str) and k in EDITION_TEXT_FIELDS:
            v = canon_text(v)
        out[k] = v
    if doc.get("versionTitle") == GERMAN_MISHNAH[0] and "versionSource" in out:
        out["versionSource"] = "german_mishnah_translation_url"
    return out


# Edition-level version fields and how the loader compared their values (text_model/migration/editions.py)
EDITION_URL_FIELDS = ("versionSource", "heversionSource", "purchaseInformationURL", "purchaseInformationImage")
EDITION_TEXT_FIELDS = (
    "versionTitleInHebrew",
    "shortVersionTitle",
    "shortVersionTitleInHebrew",
    "license",
    "versionNotes",
    "versionNotesInHebrew",
)
GERMAN_MISHNAH = (
    "Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de]",
    "https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung",
)


def _version_rules(rec: dict, act: dict, counts: Counter):
    if not ("versionTitle" in rec and "actualLanguage" in rec):
        return
    from text_model.migration.editions import canon_text, canon_url

    for key in VERSION_BLANK_FIELDS:
        if key in rec and rec[key] in ("", None):
            # absent now, or the other blank: '' where the reader used getattr(v, field, '') on a field that was null,
            # null where MongoDB held '' (a version loaded from Postgres has versionSource None when none is stored)
            if key not in act or act[key] in ("", None):
                act[key] = rec[key]
                counts["version_blank_not_stored"] += 1
    for key, canon in [(k, canon_url) for k in EDITION_URL_FIELDS] + [(k, canon_text) for k in EDITION_TEXT_FIELDS]:
        r, a = rec.get(key), act.get(key)
        if isinstance(r, str) and isinstance(a, str) and r != a and r.strip() and canon(r) == canon(a):
            act[key] = r
            counts["edition_value_spelling"] += 1
    if (
        rec.get("versionTitle") == GERMAN_MISHNAH[0]
        and act.get("versionSource") == GERMAN_MISHNAH[1]
        and rec.get("versionSource") != GERMAN_MISHNAH[1]
    ):
        act["versionSource"] = rec.get("versionSource")
        counts["german_mishnah_translation_url"] += 1


def _is_preview_leaf(value) -> bool:
    """A leaf of /api/preview: {'en': str, 'he': str}."""
    return isinstance(value, dict) and set(value) == {"en", "he"} and all(isinstance(v, str) for v in value.values())


def _is_text_array(value) -> bool:
    if not isinstance(value, list):
        return False
    return all(
        _is_text_array(x) if isinstance(x, list) else (x is None or isinstance(x, str) or _is_preview_leaf(x))
        for x in value
    )


def text_normal_form(value):
    """A text array without its empty placeholders: whitespace-only or null segments read as '', and trailing ''
    and [] dropped at every level (a preview leaf with both texts empty counts as an empty segment)."""
    if isinstance(value, list):
        items = [text_normal_form(x) for x in value]
        if any(isinstance(x, list) and x for x in items):
            # an empty string where a section (list) belongs is an empty section
            items = [[] if x == "" else x for x in items]
        elif any(isinstance(x, str) and x for x in items):
            # an empty list where a segment (string) belongs is an empty segment
            items = ["" if x == [] else x for x in items]
        while items and items[-1] in ("", []):
            items.pop()
        return items
    if _is_preview_leaf(value):
        leaf = {k: text_normal_form(v) for k, v in value.items()}
        return "" if not any(leaf.values()) else leaf
    if not isinstance(value, str):
        return ""  # null, or a number or boolean where a segment belongs (the 10 zeros of 4.1): no text
    return "" if not value.strip() else value


_DASH_DH_BOLD = re.compile(r"^<b>([^<]{1,80}?)</b>(\s*[-–—]\s)")


def dash_dh_normal_form(value):
    """Text under rule `expected_dash_dh_rendered_bold`, symmetric: a segment opening with a bold dibbur hamatchil
    followed by a dash separator loses the bold. A split dash-form string (bold on Postgres, plain in MongoDB) and a
    bold one with a dash separator (bold on both) then read the same. For hashed values only (the fingerprints): a
    visible string is checked exactly (`_dash_dh_bold`)."""
    if isinstance(value, dict):
        return {k: dash_dh_normal_form(v) for k, v in value.items()}
    if isinstance(value, list):
        return [dash_dh_normal_form(x) for x in value]
    if isinstance(value, str):
        return _DASH_DH_BOLD.sub(r"\1\2", value)
    return value


def _dash_dh_bold(rec, act) -> bool:
    """Rule `expected_dash_dh_rendered_bold` on one string: the new string is the recorded one with <b>...</b> added
    around a split dash-form dibbur hamatchil (the round-trip check's own test)."""
    if not (isinstance(rec, str) and isinstance(act, str)) or rec == act:
        return False
    from text_model.migration.dh_candidates import is_expected_dash_bold

    return is_expected_dash_bold(rec, act)


def _leaf_value_rules(rec, act, counts: Counter) -> bool:
    """Rules on one leaf value (a dict value or list item): True when `act` is to be replaced by `rec`."""
    if _dash_dh_bold(rec, act):
        counts["expected_dash_dh_rendered_bold"] += 1
        return True
    if rec != act and (rec, act) in (("", []), ([], "")):
        # a ref whose position held an empty placeholder in Mongo ('' after trimming) and has no position now ([])
        counts["empty_placeholders_not_stored"] += 1
        return True
    return False


def _explained_by_recount(key: str, rec_value, act_value, recount, counts: Counter) -> bool:
    """Rules for a value derived from the version state, given the fingerprint's recounts (recorded on MongoDB from
    the versions' text): equal to the raw recount means MongoDB's stored state is stale; equal to the recount
    without empty placeholders means the placeholders (and, if the stored value is not the raw recount, staleness
    too)."""
    if not isinstance(recount, dict):
        return False
    raw, norm = recount.get("raw"), recount.get("without_placeholders")
    if isinstance(raw, dict) and act_value == raw.get(key):
        counts["availability_stale_stored_state"] += 1
        return True
    if isinstance(norm, dict) and act_value == norm.get(key):
        counts["empty_placeholders_not_stored"] += 1
        if isinstance(raw, dict) and rec_value != raw.get(key):
            counts["availability_stale_stored_state"] += 1
        return True
    return False


def _placeholder_summary_rules(rec: dict, act: dict, counts: Counter):
    """Summaries and counts of text that also carry those of the placeholder-free form (orm_read_parity_cases.py:
    `_jagged_summary`, `index_versions`): a difference is accepted when the placeholder-free form is equal."""
    for normal_key, keys in (
        ("without_placeholders", ("sha", "leaves", "nonempty", "chars")),
        ("counts_without_placeholders", ("word_count", "char_count", "verse_count")),
        ("walk_thru_first_refs_without_placeholders", ("walk_thru_first_refs",)),
    ):
        if normal_key not in rec or rec.get(normal_key) != act.get(normal_key):
            continue
        for key in keys:
            if key in rec and rec[key] != act.get(key):
                act[key] = rec[key]
                counts["empty_placeholders_not_stored"] += 1


def _fingerprint_rules(rec: dict, act: dict, counts: Counter):
    """The library-wide fingerprints (orm_read_parity_library_test.py) carry, next to each hash, the hash of the same
    value under the rule that may explain a difference; a difference is accepted only when that hash matches."""
    if "meta_sha_normal_form" in rec:  # a version row
        if rec.get("meta_sha") != act.get("meta_sha") and rec.get("meta_sha_normal_form") == act.get(
            "meta_sha_normal_form"
        ):
            act["meta_sha"] = rec["meta_sha"]
            counts["version_metadata_normal_form"] += 1
        for key, normal in (
            ("text_sha", "text_sha_without_placeholders"),
            ("nonempty_segments", "nonempty_segments_without_placeholders"),
            ("word_count", "word_count_without_placeholders"),
        ):
            if rec.get(key) != act.get(key) and normal in rec and rec.get(normal) == act.get(normal):
                act[key] = rec[key]
                counts["empty_placeholders_not_stored"] += 1
        if rec.get("text_sha") != act.get("text_sha") and "text_sha_normal_form" in rec:
            if rec["text_sha_normal_form"] == act.get("text_sha_normal_form"):
                # placeholders dropped and dash-form dibbur hamatchil bold normalised, on both sides
                act["text_sha"] = rec["text_sha"]
                act["text_sha_without_placeholders"] = rec.get("text_sha_without_placeholders")
                counts["expected_dash_dh_rendered_bold"] += 1
    vstate = rec.get("vstate")
    if isinstance(vstate, dict) and isinstance(vstate.get("recount"), dict):  # an index fingerprint
        recount = vstate["recount"]
        for key in ("section_refs", "segment_refs"):
            if key in rec and rec[key] != act.get(key):
                if _explained_by_recount(key, rec[key], act.get(key), recount, counts):
                    act[key] = rec[key]
    if isinstance(rec.get("recount"), dict) and "content" in rec:  # the version-state part of an index fingerprint
        recount, act_recount = rec["recount"], act.get("recount")
        if isinstance(act_recount, dict):
            # Postgres stores no placeholders, so its raw recount is MongoDB's recount without them
            if act_recount.get("raw") != recount.get("raw") and act_recount.get("raw") == recount.get(
                "without_placeholders"
            ):
                act_recount["raw"] = recount.get("raw")
                counts["empty_placeholders_not_stored"] += 1
            if act_recount.get("links_count") != recount.get("links_count"):
                return  # the links changed while the suites ran: nothing about the state can be concluded
        for key in ("content", "first_section_ref"):
            if rec.get(key) != act.get(key):
                if _explained_by_recount(key, rec.get(key), act.get(key), recount, counts):
                    act[key] = rec[key]
        if rec.get("linksCount") != act.get("linksCount") and act.get("linksCount") == recount.get("links_count"):
            # Postgres counts the links (MongoDB, links domain) when the count is read; MongoDB stored it at the last
            # refresh of the state
            act["linksCount"] = rec["linksCount"]
            counts["availability_stale_stored_state"] += 1


def _version_list_reorder(rec: list, act: list) -> bool:
    """Rule `version_order_tie` for a list of version rows that carry their priority: the same versions, moved only
    among versions of equal priority (the decided order breaks those ties by primary edition and title)."""
    if len(rec) != len(act) or rec == act or not rec:
        return False
    if not all(isinstance(x, dict) and {"versionTitle", "language", "priority"} <= set(x) for x in rec + act):
        return False

    def key(x):
        return (x["versionTitle"], x["language"])

    if sorted(map(key, rec)) != sorted(map(key, act)) or len({key(x) for x in rec}) != len(rec):
        return False
    if [x["priority"] for x in rec] != [x["priority"] for x in act]:
        return False
    by_key = {key(x): x for x in act}
    act[:] = [by_key[key(x)] for x in rec]
    return True


def _walk(rec, act, counts: Counter, key=None):
    if isinstance(rec, dict) and isinstance(act, dict):
        if "$digest" in rec:
            return
        _dict_rules(rec, act, counts)
        _version_rules(rec, act, counts)
        _fingerprint_rules(rec, act, counts)
        _placeholder_summary_rules(rec, act, counts)
        for k in rec:
            if k in act:
                if _leaf_value_rules(rec[k], act[k], counts):
                    act[k] = rec[k]
                else:
                    _walk(rec[k], act[k], counts, k)
        return
    if isinstance(rec, list) and isinstance(act, list):
        if (
            rec != act
            and _is_text_array(rec)
            and _is_text_array(act)
            and text_normal_form(rec) == text_normal_form(act)
        ):
            act[:] = rec
            counts["empty_placeholders_not_stored"] += 1
            return
        if _version_list_reorder(rec, act):
            counts["version_order_tie"] += 1
        if key == "contents" and _toc_reorder(rec, act):
            counts["toc_sibling_tie_order"] += 1
        if key in VIRTUAL_BOOK_KEYS and rec != act and sorted(map(json.dumps, rec)) == sorted(map(json.dumps, act)):
            act[:] = rec
            counts["toc_sibling_tie_order"] += 1
        if len(rec) == len(act):
            for i, (x, y) in enumerate(zip(rec, act)):
                if _leaf_value_rules(x, y, counts):
                    act[i] = x
                else:
                    _walk(x, y, counts)


TITLE_LIST_CASE = ("http", "index:/api/index/titles")
NAME_CASE_PREFIX = "name:/api/name/"


def _title_list_any_order(recorded, actual) -> int:
    r = (recorded.get("body") or {}).get("books") if isinstance(recorded, dict) else None
    a = (actual.get("body") or {}).get("books") if isinstance(actual, dict) else None
    if not isinstance(r, list) or not isinstance(a, list) or r == a or Counter(r) != Counter(a):
        return 0
    moved = sum(x != y for x, y in zip(r, a))
    actual["body"]["books"] = list(r)
    return moved


class _CompletionKey:
    """The autocompleter's own sort key of a completion object for one input (sefaria/model/autospell.py,
    Completions._collect_candidates), recomputed with the live completer: a continuation of the input (the first
    block, ordered by primary flag, trie-key length and trie key, then by type order) is keyed by those; any other
    completion comes from the n-gram matcher, ordered by score (the plain tokens first, then the spell-corrected
    ones). Items with equal keys are ordered only by the order their titles were added to the library."""

    def __init__(self, name: str):
        from sefaria.model import library
        from sefaria.model.autospell import splitter
        from sefaria.utils.hebrew import has_hebrew

        completer = library.full_auto_completer("he" if has_hebrew(name) else "en")
        self.normalizer = completer.normalizer
        self.normal = self.normalizer(name.strip())
        ngram = completer.ngram_matcher

        def scores(tokens):
            found = ngram._get_scored_titles(ngram._get_real_tokens_from_possible_n_grams(tokens))
            return {title: round(score, 9) for title, score in found}

        self.plain = scores(splitter.split(self.normal))
        self.corrected = scores(completer.spell_checker.correct_phrase(self.normal))

    def __call__(self, obj):
        if not isinstance(obj, dict) or not isinstance(obj.get("title"), str):
            return None
        normal_title = self.normalizer(obj["title"])
        if normal_title.startswith(self.normal):
            return ("continuation", obj.get("type"), obj.get("order"), not obj.get("is_primary"), normal_title)
        if obj["title"] in self.plain:
            return ("ngram", self.plain[obj["title"]])
        if obj["title"] in self.corrected:
            return ("ngram_corrected", self.corrected[obj["title"]])
        return None


def _canonical(value) -> str:
    return json.dumps(value, sort_keys=True)


def _dedupe(titles):
    return list(dict.fromkeys(titles))


def _completion_tie_order(case: str, recorded, actual) -> int:
    rb = recorded.get("body") if isinstance(recorded, dict) else None
    ab = actual.get("body") if isinstance(actual, dict) else None
    if not isinstance(rb, dict) or not isinstance(ab, dict):
        return 0
    r, a = rb.get("completion_objects"), ab.get("completion_objects")
    if not isinstance(r, list) or not isinstance(a, list) or r == a or len(r) != len(a):
        return 0
    # `completions` are the objects' titles, deduplicated (Completions._trim_results)
    if rb.get("completions") != _dedupe(o.get("title") for o in r):
        return 0
    if ab.get("completions") != _dedupe(o.get("title") for o in a):
        return 0
    name = case[len(NAME_CASE_PREFIX) :].split("?", 1)[0]
    key = _CompletionKey(name)
    keys = [key(o) for o in r]
    if None in keys or keys != [key(o) for o in a]:
        return 0
    query = dict(p.split("=", 1) for p in case.split("?", 1)[1].split("&")) if "?" in case else {}
    limit = int(query.get("limit", 10))
    cut = limit and len(rb["completions"]) >= limit  # the limit ended the list: its last tie group may be partial
    i = 0
    while i < len(r):
        j = i
        while j < len(r) and keys[j] == keys[i]:
            j += 1
        last_and_cut = j == len(r) and cut
        if not last_and_cut and sorted(map(_canonical, r[i:j])) != sorted(map(_canonical, a[i:j])):
            return 0
        i = j
    moved = sum(x != y for x, y in zip(r, a))
    ab["completion_objects"], ab["completions"] = list(r), list(rb["completions"])
    return moved


def log_rule_use(suite: str, case: str, subject: str, counts) -> None:
    """Append one JSON line per case with the rules it used to SEFARIA_PARITY_RULE_LOG (totals for the report)."""
    path = os.environ.get("SEFARIA_PARITY_RULE_LOG")
    if path and counts:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"suite": suite, "case": case, "subject": subject, "rules": dict(counts)}) + "\n")


TRANSLATIONS_CASE_PREFIX = "versions:/api/texts/translations/"
DOWNLOAD_JSON_CASE = re.compile(r"^downloads:/download/version/.*\.json$")


def _translations_tie_order(recorded, actual) -> int:
    """Rule `translations_tie_order`: in /api/texts/translations/<lang>, each category's list holds the same items,
    reordered only among items whose recorded sort key (`order`) is equal."""
    moved = 0

    def walk(r, a):
        nonlocal moved
        if isinstance(r, dict) and isinstance(a, dict):
            for k in r:
                if k in a:
                    walk(r[k], a[k])
        elif isinstance(r, list) and isinstance(a, list) and r != a and len(r) == len(a):
            if not all(isinstance(x, dict) for x in r + a):
                return
            if sorted(_canonical(x) for x in r) != sorted(_canonical(x) for x in a):
                return
            # the sequence of sort keys must be the recorded one: items move only inside runs of equal keys
            if [_canonical(x.get("order")) for x in r] != [_canonical(x.get("order")) for x in a]:
                return
            moved += sum(x != y for x, y in zip(r, a))
            a[:] = r

    walk(recorded.get("body"), actual.get("body"))
    return moved


def _download_json_field_order(recorded, actual, counts: Counter) -> int:
    """Rule `download_json_field_order`: a JSON download is the same document with its fields in another order."""
    r, a = recorded.get("body"), actual.get("body")
    if not (isinstance(r, list) and isinstance(a, list)) or r == a:
        return 0
    try:
        rd, ad = json.loads("\n".join(r)), json.loads("\n".join(a))
    except ValueError:
        return 0
    _walk(rd, ad, counts)
    if rd != ad:
        return 0
    actual["body"] = list(r)
    return 1


_LINK_COUNT_DELTAS: list = []


def _link_count_delta(title: str):
    """dropped + mongo_only - pg_only of a work (expected_link_counts.json), or None when the file is missing."""
    if not _LINK_COUNT_DELTAS:
        from pathlib import Path

        path = Path(__file__).with_name("expected_link_counts.json")
        _LINK_COUNT_DELTAS.append(json.loads(path.read_text(encoding="utf-8")) if path.exists() else None)
    table = _LINK_COUNT_DELTAS[0]
    if table is None:
        return None
    e = table.get(title, {})
    return e.get("dropped", 0) + e.get("mongo_only", 0) - e.get("pg_only", 0)


def _link_count_rules(recorded, actual, counts: Counter):
    """Rule `links_count_decided_differences` on the index fingerprints of a library shard ({title: fingerprint}):
    both counts are replaced by MongoDB's when they differ by exactly the work's expected difference. Runs before the
    availability rules, which then compare the state as if the links were MongoDB's."""
    if not (isinstance(recorded, dict) and isinstance(actual, dict)):
        return
    for title, rec in recorded.items():
        act = actual.get(title)
        rv = rec.get("vstate") if isinstance(rec, dict) else None
        av = act.get("vstate") if isinstance(act, dict) else None
        if not (isinstance(rv, dict) and isinstance(av, dict)):
            continue
        rr, ar = rv.get("recount"), av.get("recount")
        if not (isinstance(rr, dict) and isinstance(ar, dict)) or not isinstance(rr.get("links_count"), int):
            continue
        mongo_now = rr["links_count"]
        delta = None
        for key, holder in (("links_count", ar), ("linksCount", av)):
            value = holder.get(key)
            if isinstance(value, int) and value != mongo_now:
                if delta is None:
                    delta = _link_count_delta(title)
                if delta is not None and mongo_now - value == delta:
                    holder[key] = mongo_now
                    counts["links_count_decided_differences"] += 1


def apply_rules(suite: str, case: str, subject: str, recorded, actual) -> Counter:
    counts = Counter()
    if suite == "orm_read_library" and case == "fingerprints":
        _link_count_rules(recorded, actual, counts)
    if suite == "http" and case.startswith(TRANSLATIONS_CASE_PREFIX):
        counts["translations_tie_order"] += _translations_tie_order(recorded, actual)
    if suite == "http" and DOWNLOAD_JSON_CASE.match(case):
        counts["download_json_field_order"] += _download_json_field_order(recorded, actual, counts)
    if (suite, case) == TITLE_LIST_CASE:
        counts["title_list_any_order"] += _title_list_any_order(recorded, actual)
    if suite == "http" and case.startswith(NAME_CASE_PREFIX):
        counts["completion_tie_order"] += _completion_tie_order(case, recorded, actual)
    counts = +counts
    _walk(recorded, actual, counts)
    return counts
