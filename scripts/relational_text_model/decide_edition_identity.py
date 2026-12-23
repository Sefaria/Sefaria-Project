"""Generate edition_identity_decisions.csv from the metadata dump (versions.jsonl, index.json)."""

import collections
import csv
import html
import json
import re
import sys
import unicodedata
from urllib.parse import unquote, urlparse

from rapidfuzz.distance import Levenshtein

V_ALL = [json.loads(line) for line in open("versions.jsonl")]
INDEX = json.load(open("index.json"))
V = [v for v in V_ALL if v["title"] in INDEX]
ORPHANS = [v for v in V_ALL if v["title"] not in INDEX]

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

# basis code -> policy. "work": every version its own edition; "family": one edition per work family,
# families joined when they share a specific source URL; "one": the whole (versionTitle, language) group.
PER_WORK = {
    # platform / crowd label: unrelated contributors per work
    "Sefaria Community Translation": "platform_crowd",
    "Google Translate": "machine_translation",
    "google translate": "machine_translation",
    "Google translate": "machine_translation",
    "Google translate ": "machine_translation",
    # placeholders: no edition information in the title at all
    "pending": "placeholder_title",
    "1": "placeholder_title",
    "unknown": "placeholder_title",
    "test": "placeholder_title",
    "Public Domain": "placeholder_title",
    "Rashi": "placeholder_title",
    "rashi": "placeholder_title",
}
FAMILY = {
    # digital libraries / sites: one digitisation per work family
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
    # credit lines: a person / publisher, not a named publication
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
# URLs that are a site's landing/download/category page or truncated junk: never evidence of one publication
GENERIC_URLS = {
    "nli.org.il/he/books/NNL01",
    "toratemetfreeware.com/index.html?downloads",
    "sefaria.org/texts",
    'he.wikisource.org/wiki/קטגוריה:מלבי"ם_על_המקרא',
    "he.wikisource.org/wiki/תלמוד_בבלי",
}
CORPUS_TOP = {"Tanakh": ("Torah", "Prophets", "Writings"), "Mishnah": ("Seder",), "Tosefta": ("Seder",)}


def norm_url(s):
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


def family(title):
    i = INDEX[title]
    c = i.get("categories") or []
    if i.get("collective_title"):
        return i["collective_title"]
    if len(c) > 1 and c[0] in ("Tanakh",) and c[1] in CORPUS_TOP["Tanakh"]:
        return "Tanakh"
    if len(c) > 1 and c[0] in ("Mishnah", "Tosefta") and (c[1].startswith("Seder") or c[0] == "Tosefta"):
        return c[0]
    if c[:2] in (["Talmud", "Bavli"], ["Talmud", "Yerushalmi"]) and (len(c) < 3 or c[2].startswith("Seder")):
        return "/".join(c[:2])
    if c[:2] in (["Halakhah", "Mishneh Torah"], ["Halakhah", "Shulchan Arukh"], ["Halakhah", "Tur"]):
        return "/".join(c[:2])
    return "/".join(c)


def policy(vt, n):
    if n == 1:
        return "single", "single_work"
    if not vt.strip():
        return "work", "blank_title"
    if vt.startswith("Sefaria Community Translation"):
        return "work", "platform_crowd"
    if vt in PER_WORK:
        return "work", PER_WORK[vt]
    if LANG_ONLY.match(vt):
        return "work", "language_only_title"
    if vt in FAMILY:
        return "family", FAMILY[vt]
    if PLACE_YEAR.match(vt) or PLACE_EDITION.match(vt):
        return "family", "place_year_title"
    return "one", "named_publication"


def clusters(vs, mode):
    """Union-find: start from per-work or per-family nodes; join nodes sharing a specific source URL."""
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
    for v in vs:
        node[v["_id"]] = ("work", v["title"]) if mode == "work" else ("family", family(v["title"]))
        find(node[v["_id"]])
        u = norm_url(v.get("versionSource"))
        if u:
            union(node[v["_id"]], ("url", u))
    comp = collections.defaultdict(list)
    for v in vs:
        comp[find(node[v["_id"]])].append(v)
    return list(comp.values())


def norm_title(t):
    t = unicodedata.normalize("NFKC", html.unescape(t)).casefold()
    return " ".join(re.sub(r"[^\w\[\]]+", " ", t).split())


def title_variants(groups):
    """Other versionTitle strings (same actualLanguage) that equal this one after normalisation or are within
    Levenshtein distance 2 of it (normalised, length >= 8, same numbers and [xx] tags). Informational: never merged."""
    by_lang = collections.defaultdict(list)
    for vt, lang in groups:
        by_lang[lang].append(vt)
    out = collections.defaultdict(list)
    for lang, vts in by_lang.items():
        normed = [(vt, norm_title(vt)) for vt in vts]
        for i, (a, na) in enumerate(normed):
            for b, nb in normed[i + 1 :]:
                kind = None
                if na == nb:
                    kind = "same_after_normalisation"
                elif (
                    re.findall(r"\d+|\[\w+\]", na) == re.findall(r"\d+|\[\w+\]", nb)
                    and min(len(na), len(nb)) >= 8
                    and abs(len(na) - len(nb)) <= 2
                    and Levenshtein.distance(na, nb, score_cutoff=2) <= 2
                ):
                    kind = "edit_distance_le_2"
                if kind:
                    out[(a, lang)].append(f"{kind}:{b}")
                    out[(b, lang)].append(f"{kind}:{a}")
    return out


def main(out_csv):
    groups = collections.defaultdict(list)
    for v in V:
        groups[(v["versionTitle"], v["actualLanguage"])].append(v)
    variants = title_variants(groups)
    rows = []
    for (vt, lang), vs in groups.items():
        pol, basis = policy(vt, len(vs))
        base_key = f"{lang}|{vt}"
        if pol in ("single", "one"):
            parts = [vs]
        else:
            parts = clusters(vs, pol)
        for part in parts:
            if len(parts) == 1:
                key = base_key
                decision = "single" if pol == "single" else "merged"
            else:
                decision = "split"
                if pol == "work" and len({v["title"] for v in part}) == 1:
                    key = f"{base_key}|work={part[0]['title']}"
                else:
                    fams = sorted({family(v["title"]) for v in part})
                    key = f"{base_key}|family={'+'.join(fams)}"
                    if pol == "work":
                        key = f"{base_key}|works={'+'.join(sorted(v['title'] for v in part))}"
            for v in part:
                rows.append(
                    {
                        "version_id": v["_id"],
                        "index_title": v["title"],
                        "versionTitle": vt,
                        "language": v["language"],
                        "actualLanguage": lang,
                        "edition_group_key": key,
                        "decision": decision,
                        "basis": basis,
                        "group_size": len(vs),
                        "edition_size": len(part),
                        "work_family": family(v["title"]),
                        "title_variants": " || ".join(sorted(variants.get((vt, lang), []))),
                    }
                )
    keys = collections.Counter(r["edition_group_key"] for r in rows)
    assert len(rows) == len(V) and len({r["version_id"] for r in rows}) == len(V)
    # a work appears at most once per edition
    seen = collections.Counter((r["edition_group_key"], r["index_title"]) for r in rows)
    assert max(seen.values()) == 1, [k for k, n in seen.items() if n > 1]
    rows.sort(key=lambda r: (r["actualLanguage"], r["versionTitle"], r["edition_group_key"], r["index_title"]))
    for v in sorted(ORPHANS, key=lambda v: v["title"]):
        rows.append(
            {
                "version_id": v["_id"],
                "index_title": v["title"],
                "versionTitle": v["versionTitle"],
                "language": v["language"],
                "actualLanguage": v["actualLanguage"],
                "edition_group_key": "",
                "decision": "not_migrated",
                "basis": "orphan_version",
                "group_size": 0,
                "edition_size": 0,
                "work_family": "",
                "title_variants": "",
            }
        )
    with open(out_csv, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("versions", len(rows), "orphans", len(ORPHANS), "editions", len(keys))


if __name__ == "__main__":
    main(sys.argv[1])
