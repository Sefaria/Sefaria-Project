"""Edition identity and edition-level values, decided inside the migration.

This is the rule set of `docs/text-data-model/reports/edition_identity_decisions.md` (section 2, R1-R6) and its
storage rule (section 4), as amended by the owner on 2026-11-26:

* Sefaria Community Translation is one edition per (versionTitle, actualLanguage) group, not one per book (ruling 3);
  per-book differences become EDITION_WORK overrides.
* German Mishnah (`GERMAN_MISHNAH_RULE`): every translation tractate carries the talmud.de URL, the commentary works
  keep the NLI record (ruling 4). Every value the rule changes is reported.
* `digitizedBySefaria`: a missing value stays missing (ruling 6). The boolean has no "no value" override, so an
  edition holds a digitized flag only when none of its works lacks one; otherwise the edition value is NULL and every
  work that has a value carries it as an override.

Grouping (`group_versions`):

* R1: a (versionTitle, actualLanguage) group is one edition when its title names a publication.
* R2/R3: generic titles (lists and patterns below) split: per work (crowd, machine translation, placeholder,
  language-only titles) or per work family (sites, credit lines, bare place and year...), joining parts that share a
  specific source URL.
* A multi-work group whose title is on no list and was not among the groups reviewed for the local dump
  (`data/edition_groups_reviewed.txt`) is new data: it is reported (`edition_group_not_reviewed`) and split per work
  (R6, "when unsure, split"); an editor merges it later if it is one publication.
* An optional decisions CSV (`--edition-decisions-csv`, column `edition_group_key` per `version_id`) overrides the
  computed key of the versions it lists.

Storage (`edition_values`): for each field the edition value is the canonical value shared by more than half of the
edition's works (most common spelling), else NULL; a work whose canonical value differs gets its raw value as an
override, a blank work under a non-blank edition gets `''` (explicit "no value"). Canonical comparison ignores HTML
escaping, NFKC, whitespace and case, and for URLs also scheme, `www.`, trailing slash and percent-encoding (the 516
source-URL spelling normalisations are owner-accepted).
"""

from __future__ import annotations

import collections
import csv
import html
import os
import re
import unicodedata
from urllib.parse import unquote, urlparse

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
REVIEWED_GROUPS_FILE = os.path.join(DATA_DIR, "edition_groups_reviewed.txt")

# Mongo field -> (EDITION column = EDITION_WORK override column, kind)
EDITION_FIELDS = {
    "versionTitleInHebrew": ("title_he", "text"),
    "shortVersionTitle": ("short_title", "text"),
    "shortVersionTitleInHebrew": ("short_title_he", "text"),
    "license": ("license", "text"),
    "versionSource": ("origin_url", "url"),
    "heversionSource": ("origin_url_he", "url"),
    "purchaseInformationURL": ("purchase_url", "url"),
    "purchaseInformationImage": ("purchase_image_url", "url"),
    "versionNotes": ("description", "text"),
    "versionNotesInHebrew": ("description_he", "text"),
    "digitizedBySefaria": ("is_digitized_by_sefaria", "bool"),
}
OVERRIDE_COLUMNS = [col for col, _ in EDITION_FIELDS.values()]

PLACES = [
    "Warsaw",
    "Jerusalem",
    "Vilna",
    "Piotrków",
    "Piotrkow",
    "Munkatch",
    "Lemberg",
    "Frankfurt am Main",
    "Tel Aviv",
    "Zholkva",
    "Shtettin",
    "Kvutsat Yavne",
]
PLACE_YEAR = re.compile(r"^\s*(%s)[,;]?\s+\d{4}(\s*[-–]\s*\d{2,4})?\.?\s*$" % "|".join(map(re.escape, PLACES)))
PLACE_EDITION = re.compile(r"^\s*(Vilna|Venice)\s+(Edition|edition|Ed)\.?\s*$")
LANG_ONLY = re.compile(
    r"^\s*(\[[a-z]{2,3}[\[\]]|German \[de\]|En Français|Español|Português|Français|English|Hebrew)\s*$"
)
PER_WORK = {
    "Google Translate": "machine_translation",
    "google translate": "machine_translation",
    "Google translate": "machine_translation",
    "Google translate ": "machine_translation",
    "pending": "placeholder_title",
    "1": "placeholder_title",
    "unknown": "placeholder_title",
    "test": "placeholder_title",
    "Public Domain": "placeholder_title",
    "Rashi": "placeholder_title",
    "rashi": "placeholder_title",
}
FAMILY = {
    "Wikisource": "platform_site",
    "wikisource": "platform_site",
    "Wikitext": "platform_site",
    "Wikisource Edition": "platform_site",
    "Daat": "platform_site",
    "Mechon Mamre": "platform_site",
    "Mechon-Mamre": "platform_site",
    "Torat Emet": "platform_site",
    "ToratEmet": "platform_site",
    "Torat-Emet": "platform_site",
    "Torat Emet 357": "platform_release",
    "Torat Emet 363": "platform_release",
    "Torat Emet 370": "platform_release",
    "On Your Way": "platform_site",
    "On Your Way ": "platform_site",
    "OYW": "platform_site",
    "On Your Way -- new": "platform_site",
    "On Your Way - new": "platform_site",
    "On Your Way New": "platform_site",
    "On Your Way new": "platform_site",
    "OnYourWay": "platform_site",
    "VBM Torah": "platform_site",
    "YU Torah miTzion Beit Midrash": "platform_site",
    "YU Torah miTzion Beit Midras": "platform_site",
    "Matan": "platform_site",
    "rabenubook": "platform_site",
    "Sefaria Edition": "platform_project",
    "Sefaria Vocalized Edition": "platform_project",
    "Sefaria vocalized edition": "platform_project",
    "Mikraot Gedolot": "genre_title",
    "Kehot Publication Society": "publisher_only",
    "https://korenpub.co.il/collections/the-noe-edition-koren-talmud-bavli-1": "url_as_title",
    "Rabbi Mike Feuer, Jerusalem Anthology": "credit_line",
    "Publicado em 5784, Saymon Pires da Silva [pt]": "credit_line",
    "Publicado em 5784, Saymon Pires da Silva 2 [pt]": "credit_line",
    "Rabbi Mark Greenspan": "credit_line",
    "Rabbi Mark B Greenspan": "credit_line",
    "Ami Silver, 2020": "credit_line",
    "Natan Waingortin": "credit_line",
    "Rabbi David Schwartz, 2019": "credit_line",
    "Trans. Betzalel Avraham Feinstein, 2026": "credit_line",
    "Maggid Books, 2024": "credit_line",
    "Maggid Books and the Orthodox Union, 2009-2019": "credit_line",
    "Koren Publishers, Jerusalem, 2013": "credit_line",
    "English Edition; Koren Publishers Jerusalem, 2017": "credit_line",
    "Hebrew Edition; Koren Publishers Jerusalem, 2017": "credit_line",
    "English Edition; Koren Publishers Jerusalem, 2019": "credit_line",
    "Mossad Harav Kook, Jerusalem 1963": "credit_line",
    "Herzog-Tevunot, 2022": "credit_line",
    "Translation by Rabbi Robert Alpert, 2023": "credit_line",
    "Tanslation by Rabbi Ephraim Piekarski": "credit_line",
}
GENERIC_URLS = {
    "nli.org.il/he/books/NNL01",
    "toratemetfreeware.com/index.html?downloads",
    "sefaria.org/texts",
    'he.wikisource.org/wiki/קטגוריה:מלבי"ם_על_המקרא',
    "he.wikisource.org/wiki/תלמוד_בבלי",
}
CORPUS_TANAKH = ("Torah", "Prophets", "Writings")

# Owner ruling 4 (2026-11-26): the German Mishnah translation tractates all carry the talmud.de URL; its commentary
# works ("German Commentary on Mishnah X", "German Commentary, Introduction...") keep the NLI record.
GERMAN_MISHNAH_RULE = {
    "name": "german_mishnah_translation_url",
    "versionTitle": "Mischnajot mit deutscher Übersetzung und Erklärung. Berlin 1887-1933 [de]",
    "field": "versionSource",
    "translation_url": "https://www.talmud.de/tlmd/die-deutsche-mischna-uebersetzung",
}


def is_translation_tractate(index_title: str) -> bool:
    return index_title.startswith("Mishnah ") or index_title == "Pirkei Avot"


def apply_owner_value_rules(version: dict) -> list[tuple[str, object, object, str]]:
    """Owner-approved deliberate value changes, applied to the version dict in place. Returns (field, old, new,
    rule) for every value changed (reported in the load report)."""
    changes = []
    r = GERMAN_MISHNAH_RULE
    if version.get("versionTitle") == r["versionTitle"] and is_translation_tractate(version.get("title", "")):
        old = version.get(r["field"])
        # a spelling variant of the same URL (trailing slash) is not a change; it is kept as written
        if is_blank(old) or canon_url(old) != canon_url(r["translation_url"]):
            version[r["field"]] = r["translation_url"]
            changes.append((r["field"], old, r["translation_url"], r["name"]))
    return changes


# ---------------------------------------------------------------------------------------------------------------------
# canonical values (noise normalisation)
# ---------------------------------------------------------------------------------------------------------------------

BLANK = ("<blank>",)


def is_blank(x) -> bool:
    return x is None or (isinstance(x, str) and not x.strip())


def canon_text(s: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", html.unescape(s)).split()).casefold()


def canon_url(s: str) -> str:
    s = unquote(canon_text(s).strip("'\""))
    s = re.sub(r"^[a-z]+://", "", s)
    s = re.sub(r"^www\.", "", s)
    return s.rstrip("/")


def canon(x, kind):
    if is_blank(x):
        return BLANK
    if kind == "bool":
        return bool(x)
    if not isinstance(x, str):
        return x
    return canon_url(x) if kind == "url" else canon_text(x)


def pick_edition_value(raws: list, kind: str):
    """(stored edition value or None, canonical edition value): the canonical value of more than half of the works,
    in its most common spelling; None when no value has a majority or the majority is blank."""
    by_canon = collections.defaultdict(list)
    for r in raws:
        by_canon[canon(r, kind)].append(r)
    c, members = sorted(by_canon.items(), key=lambda kv: (-len(kv[1]), kv[0] is BLANK, repr(kv[0])))[0]
    if c is BLANK or (len(raws) > 1 and len(members) * 2 <= len(raws)):
        return None, BLANK
    spellings = collections.Counter(repr(m) for m in members)
    top = sorted(spellings.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    return next(m for m in members if repr(m) == top), c


def edition_values(versions: list[dict]):
    """Edition column values and per-version overrides ({version id: {column: value}})."""
    values, overrides = {}, collections.defaultdict(dict)
    for field, (col, kind) in EDITION_FIELDS.items():
        raws = [v.get(field) for v in versions]
        if kind == "bool":
            if any(is_blank(r) for r in raws) and not all(is_blank(r) for r in raws):
                # ruling 6: a missing flag stays missing, so the edition holds none and the works carry theirs
                values[col] = None
                for v in versions:
                    if not is_blank(v.get(field)):
                        overrides[str(v["_id"])][col] = bool(v.get(field))
                continue
            value, c = pick_edition_value(raws, kind)
            values[col] = None if value is None else bool(value)
            for v in versions:
                if canon(v.get(field), kind) != c:
                    overrides[str(v["_id"])][col] = bool(v.get(field))
            continue
        value, c = pick_edition_value(raws, kind)
        values[col] = value
        for v in versions:
            r = v.get(field)
            rc = canon(r, kind)
            if rc == c:
                continue
            overrides[str(v["_id"])][col] = "" if rc is BLANK else r
    return values, overrides


# ---------------------------------------------------------------------------------------------------------------------
# grouping
# ---------------------------------------------------------------------------------------------------------------------


def norm_url_for_join(s):
    if not isinstance(s, str):
        return None
    s = s.strip().strip("'\"")
    if "://" not in s:
        return None
    m = re.search(r"NNL_ALEPH\d+", s)
    if m:
        return "nli:" + m.group(0)
    p = urlparse(s)
    h = p.netloc.lower()
    h = h[4:] if h.startswith("www.") else h
    h = h.replace(".m.wikisource", ".wikisource")
    path = unquote(p.path).rstrip("/")
    if not path and not p.query:
        return None
    u = h + path + ("?" + p.query if p.query else "")
    return None if u in GENERIC_URLS else u


def work_family(index_doc: dict) -> str:
    c = index_doc.get("categories") or []
    if index_doc.get("collective_title"):
        return index_doc["collective_title"]
    if len(c) > 1 and c[0] == "Tanakh" and c[1] in CORPUS_TANAKH:
        return "Tanakh"
    if len(c) > 1 and c[0] in ("Mishnah", "Tosefta") and (c[1].startswith("Seder") or c[0] == "Tosefta"):
        return c[0]
    if c[:2] in (["Talmud", "Bavli"], ["Talmud", "Yerushalmi"]) and (len(c) < 3 or c[2].startswith("Seder")):
        return "/".join(c[:2])
    if c[:2] in (["Halakhah", "Mishneh Torah"], ["Halakhah", "Shulchan Arukh"], ["Halakhah", "Tur"]):
        return "/".join(c[:2])
    return "/".join(c)


def policy(vt: str, n_works: int, reviewed: set | None, key: str):
    """(mode, basis): mode one | work | family."""
    if n_works == 1:
        return "one", "single_work"
    if not vt.strip():
        return "work", "blank_title"
    if vt.startswith("Sefaria Community Translation"):
        return "one", "platform_crowd_one_per_language"  # owner ruling 3
    if vt in PER_WORK:
        return "work", PER_WORK[vt]
    if LANG_ONLY.match(vt):
        return "work", "language_only_title"
    if vt in FAMILY:
        return "family", FAMILY[vt]
    if PLACE_YEAR.match(vt) or PLACE_EDITION.match(vt):
        return "family", "place_year_title"
    if reviewed is not None and key not in reviewed:
        return "work", "not_reviewed"
    return "one", "named_publication"


def _clusters(versions, mode, index_docs):
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    node = {}
    for v in versions:
        vid = str(v["_id"])
        node[vid] = ("work", v["title"]) if mode == "work" else ("family", work_family(index_docs[v["title"]]))
        find(node[vid])
        u = norm_url_for_join(v.get("versionSource"))
        if u:
            union(node[vid], ("url", u))
    comp = collections.defaultdict(list)
    for v in versions:
        comp[find(node[str(v["_id"])])].append(v)
    return list(comp.values())


def read_reviewed_groups(path: str = REVIEWED_GROUPS_FILE) -> set | None:
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return {line.rstrip("\n") for line in f if line.strip() and not line.startswith("#")}


def read_decisions_csv(path: str | None) -> dict:
    """Optional override input: {version_id: edition_group_key} (rows with decision not_migrated are ignored)."""
    if not path:
        return {}
    out = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if (row.get("decision") or "").strip() == "not_migrated" or not row.get("edition_group_key"):
                continue
            if row.get("version_id"):
                out[row["version_id"]] = row["edition_group_key"]
    return out


def group_versions(
    versions: list[dict], index_docs: dict, reviewed: set | None, decisions: dict | None = None, problem=None
):
    """List of editions: {key, title, language, basis, versions}. `problem(code, key, detail, severity)` reports."""
    groups = collections.defaultdict(list)
    for v in versions:
        groups[(v["versionTitle"], v.get("actualLanguage") or v.get("language"))].append(v)
    editions = []
    for (vt, lang), vs in groups.items():
        base_key = f"{lang}|{vt}"
        mode, basis = policy(vt, len({v["title"] for v in vs}), reviewed, base_key)
        if basis == "not_reviewed" and problem:
            problem(
                "edition_group_not_reviewed",
                base_key,
                {"works": len(vs), "rule": "split per work until an editor decides (R6)"},
                "warning",
            )
        parts = [vs] if mode == "one" else _clusters(vs, mode, index_docs)
        for part in parts:
            if len(parts) == 1:
                key = base_key
            elif mode == "work" and len({v["title"] for v in part}) == 1:
                key = f"{base_key}|work={part[0]['title']}"
            elif mode == "work":
                key = f"{base_key}|works={'+'.join(sorted(v['title'] for v in part))}"
            else:
                key = f"{base_key}|family={'+'.join(sorted({work_family(index_docs[v['title']]) for v in part}))}"
            editions.append({"key": key, "title": vt, "language": lang, "basis": basis, "versions": part})
    if decisions:
        by_key = {}
        moved = []
        for e in editions:
            keep = []
            for v in e["versions"]:
                k = decisions.get(str(v["_id"]))
                if k and k != e["key"]:
                    moved.append((k, v))
                else:
                    keep.append(v)
            e["versions"] = keep
            if keep:
                by_key[e["key"]] = e
        for k, v in moved:
            e = by_key.setdefault(
                k,
                {
                    "key": k,
                    "title": v["versionTitle"],
                    "language": v.get("actualLanguage"),
                    "basis": "decisions_csv",
                    "versions": [],
                },
            )
            e["versions"].append(v)
            if problem:
                problem("edition_key_from_decisions_csv", str(v["_id"]), {"key": k}, "info")
        editions = list(by_key.values())
    return editions
