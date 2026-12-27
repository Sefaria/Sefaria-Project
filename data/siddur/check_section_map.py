"""Check the siddur section map and report, for every pair of siddurim, which prayers have a node in both.

    python3 -I check_section_map.py siddur-section-map.json            # structure + coverage, offline
    python3 -I check_section_map.py siddur-section-map.json --online   # also against the live library

Offline checks use the paragraph counts stored on each position. --online re-reads each
book from www.sefaria.org: every ref must be a section (or a paragraph or range inside one) that still
exists, and every paragraph anchor's recorded first words must still open that paragraph (drift check).
Exits 1 if any check fails.
"""

import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
from collections import Counter, defaultdict

API = "https://www.sefaria.org/api"
REF_RE = re.compile(r"^(.*?)(?: (\d+)(?:-(\d+))?)?$")


def norm(ref):
    return re.sub(r"\s+", " ", (ref or "").replace("_", " ")).replace(" ,", ",").strip()


def split_ref(ref):
    m = REF_RE.match(norm(ref))
    return m.group(1), (int(m.group(2)) if m.group(2) else None), (int(m.group(3)) if m.group(3) else None)


def get(url):
    with urllib.request.urlopen(url, timeout=90) as r:
        return json.load(r)


def plain(s):
    """Hebrew without vowels, cantillation, tags or punctuation, for comparing first words."""
    s = re.sub(r"<[^>]+>", " ", s or "")
    s = "".join(c for c in unicodedata.normalize("NFD", s) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^א-ת ]", " ", s).split())


class Map:
    def __init__(self, data):
        self.d = data
        self.books = data["books"]
        self.prayers = {p["key"]: p for p in data["prayers"]}
        self.positions = data["positions"]
        # Each position carries its section's paragraph count, so offline checks need no network. Refs are stored
        # exactly as the library names them (some titles end in a space); `sections` is keyed by the normalised
        # form for matching URLs, `exact` by the stored form for checking refs.
        self.sections = {t: {norm(p["ref"]): p.get("paragraphs") for p in poss} for t, poss in self.positions.items()}
        self.exact = {t: {p["ref"]: p.get("paragraphs") for p in poss} for t, poss in self.positions.items()}

    def split(self, ref):
        """(section, first paragraph, last paragraph). A known section name wins over reading a trailing
        number as a paragraph: some sections are titled with a number ("..., Psalm 92")."""
        n = norm(ref)
        if any(n in secs for secs in self.sections.values()):
            return n, None, None
        return split_ref(n)

    def paragraphs(self, title, path):
        return self.sections.get(title, {}).get(path)

    def resolve(self, ref, target):
        """The POC's rule, keyed by book: same prayer, else fallback chain, else service start, else book."""
        path, para, _ = self.split(ref)
        source = next((t for t in self.books if path == t or path.startswith(t + ", ")), None)
        if source == target:
            return ref, "same"
        poss = self.positions.get(source, [])
        pos = next((p for p in poss if norm(p["ref"]) == path), None) or next(
            (p for p in poss if norm(p["ref"]).startswith(path + ", ")), None
        )
        if not pos:
            return target, "book"
        key = pos.get("anchor")
        for start, k, *_ in pos.get("segAnchors") or []:
            if start <= (para or 1):
                key = k
        service, seen, hops = None, set(), 0
        while key and key in self.prayers and key not in seen:
            seen.add(key)
            p = self.prayers[key]
            service = service or p["service"]
            r = p["refs"].get(target)
            if r:
                return r, "prayer" if hops == 0 else "fallback"
            hops += 1
            start_key = f"{p['service']}/start"
            key = p.get("fallback") or (start_key if start_key in self.prayers and start_key not in seen else None)
        start = self.books[target].get("services", {}).get(service)
        return (start, "service") if start else (target, "book")


warnings = []


def check(m, online=False):
    problems = []
    keys = set(m.prayers)

    def check_ref(ref, where, title):
        exact = m.exact.get(title, {})
        if ref in exact:
            path, a, b, n = ref, None, None, exact[ref]
        else:
            mm = re.match(r"^(.*) (\d+)(?:-(\d+))?$", ref)
            if not mm or mm.group(1) not in exact:
                hint = (
                    " (spacing differs from the library's title)"
                    if norm(ref) in m.sections.get(title, {}) or (mm and norm(mm.group(1)) in m.sections.get(title, {}))
                    else " (a parent node?)"
                )
                problems.append(f"{where}: not an exact section of {title}{hint}: {ref}")
                return
            path, a, b = mm.group(1), int(mm.group(2)), int(mm.group(3)) if mm.group(3) else None
            n = exact[path]
        for x in (a, b):
            if x is not None and not 1 <= x <= n:
                problems.append(f"{where}: paragraph {x} outside 1..{n}: {ref}")
        if a and b and b < a:
            problems.append(f"{where}: backwards range: {ref}")

    for nk, n in m.d["nusachim"].items():
        for t in n["books"]:
            if m.books.get(t, {}).get("nusach") != nk:
                problems.append(f"nusachim[{nk}] lists {t}, whose nusach is {m.books.get(t, {}).get('nusach')}")
    for t, b in m.books.items():
        for sv, r in (b.get("services") or {}).items():
            if r:
                check_ref(r, f"books[{t}].services[{sv}]", t)
    for k, p in m.prayers.items():
        for t, r in p["refs"].items():
            if t not in m.books:
                problems.append(f"prayers[{k}]: unknown book {t}")
            elif r:
                check_ref(r, f"prayers[{k}]", t)
        missing = [t for t in m.books if t not in p["refs"]]
        if missing:
            problems.append(f"prayers[{k}]: no entry (ref or null) for {missing}")
        if p.get("fallback") and p["fallback"] not in keys:
            problems.append(f"prayers[{k}]: unknown fallback {p['fallback']}")
        seen, f = {k}, p.get("fallback")
        while f in m.prayers:
            if f in seen:
                problems.append(f"prayers[{k}]: fallback cycle")
                break
            seen.add(f)
            f = m.prayers[f].get("fallback")
        if not all(p.get("names", {}).get(x) for x in ("en", "he")):
            problems.append(f"prayers[{k}]: missing en or he name")
    for t in m.books:
        if t not in m.positions:
            problems.append(f"positions: no entry for {t}")
    for t, poss in m.positions.items():
        got = [norm(p["ref"]) for p in poss]
        dupes = sorted({g for g in got if got.count(g) > 1})
        if dupes:
            # A book can give sibling sections the same title; only the first is reachable by ref.
            warnings.append(f"positions[{t}]: sections share a title, only the first is addressable: {dupes}")
        for p in poss:
            if not isinstance(p.get("paragraphs"), int):
                problems.append(f"positions[{t}] {p['ref']}: needs its paragraph count")
            if p.get("anchor") and p["anchor"] not in keys:
                problems.append(f"positions[{t}] {p['ref']}: unknown anchor {p['anchor']}")
            last = 0
            for sa in p.get("segAnchors") or []:
                if sa[1] not in keys:
                    problems.append(f"positions[{t}] {p['ref']}: unknown segAnchor key {sa[1]}")
                if sa[0] <= last:
                    problems.append(f"positions[{t}] {p['ref']}: segAnchors not increasing")
                last = sa[0]
                n = m.paragraphs(t, norm(p["ref"]))
                if n is not None and not 1 <= sa[0] <= n:
                    problems.append(f"positions[{t}] {p['ref']}: segAnchor paragraph {sa[0]} outside 1..{n}")

    if online:
        problems += check_online(m)
    return problems


def check_online(m):
    problems = []
    for t, b in m.books.items():
        idx = get(f"{API}/v2/index/{urllib.parse.quote(t.replace(' ', '_'))}?with_content_counts=1")
        live = []

        def walk(node, path):
            here = path if node.get("default") or node.get("key") == "default" else path + [node.get("title", "")]
            if node.get("nodes"):
                for ch in node["nodes"]:
                    walk(ch, here)
            else:
                c = node.get("content_counts")
                live.append((", ".join(here).strip(), c if isinstance(c, int) else len(c or [])))

        for ch in idx["schema"]["nodes"]:
            walk(ch, [t])
        got = [(p["ref"], p.get("paragraphs")) for p in m.positions[t]]
        if [g[0] for g in got] != [x[0] for x in live]:
            lp, gp = {x[0] for x in live}, {g[0] for g in got}
            problems.append(
                f"online: positions[{t}] must list every live section once, exactly as titled, in book order "
                f"(missing {len(lp - gp)}, extra {len(gp - lp)})"
            )
        else:
            for (path, n), (_, ln) in zip(got, live):
                if n != ln:
                    problems.append(f"online: {path} has {ln} paragraphs, map recorded {n}")
        for p in m.positions[t]:
            if not p.get("segAnchors"):
                continue
            # Paragraph numbers belong to one Hebrew version, recorded per section: a book's default
            # Hebrew text can come from different versions in different sections.
            version = p.get("textVersion")
            q = f"?version=hebrew|{urllib.parse.quote(version)}" if version else "?version=hebrew"
            d = get(f"{API}/v3/texts/{urllib.parse.quote(norm(p['ref']).replace(' ', '_'))}{q}&return_format=text_only")
            text = (d.get("versions") or [{}])[0].get("text") or []
            for sa in p["segAnchors"]:
                words = sa[2] if len(sa) > 2 else ""
                para = text[sa[0] - 1] if 0 < sa[0] <= len(text) else ""
                if words and not plain(para).startswith(plain(words)):
                    problems.append(f"drift: {p['ref']} {sa[0]} should start {words!r}, starts {plain(para)[:40]!r}")
    return problems


def coverage(m):
    """For every prayer start (section or paragraph anchor) in each siddur, whether each other siddur has a node
    for that prayer. No node is a fact about the book, recorded in the map as a null ref, not a mapping failure."""
    rows = defaultdict(Counter)
    for src, poss in m.positions.items():
        keys = []
        for p in poss:
            keys += [p["anchor"]] if p.get("anchor") else []
            keys += [sa[1] for sa in p.get("segAnchors") or []]
        for key in keys:
            for tgt in m.books:
                if tgt != src:
                    rows[(src, tgt)]["node" if m.prayers[key]["refs"].get(tgt) else "no node"] += 1
    return rows


def main():
    m = Map(json.load(open(sys.argv[1])))
    problems = check(m, online="--online" in sys.argv)
    titles = list(m.books)
    short = {t: m.books[t].get("short", t) for t in titles}
    print(
        f"{len(m.prayers)} prayers, {len(titles)} books, "
        f"{sum(len(v) for v in m.positions.values())} sections positioned"
    )
    rows = coverage(m)
    print(
        "\nPrayer starts in the row's siddur that have a node in the column's siddur (the rest have none, noted in the map):"
    )
    print(" " * 24 + "".join(f"{short[t][:10]:>11}" for t in titles))
    for src in titles:
        cells = []
        for tgt in titles:
            c = rows.get((src, tgt))
            cells.append("—" if not c else f"{100 * c['node'] / (sum(c.values()) or 1):.0f}%")
        print(f"  {short[src]:<22}" + "".join(f"{x:>11}" for x in cells))
    for w in warnings:
        print("warning:", w)
    if problems:
        print(f"\n{len(problems)} problems:")
        for p in problems:
            print(" -", p)
        sys.exit(1)
    print("\nOK")


if __name__ == "__main__":
    main()
