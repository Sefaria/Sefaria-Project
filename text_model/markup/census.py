"""Read-only census of every string in the Mongo `texts` collection: parse, render, compare, count.

Run from the project root, e.g. as a pre-flight check on any environment:

    ./venv/bin/python -m text_model.markup.census --workers 8 --report /path/to/markup_census.md --json out.json

Mongo comes from Sefaria's normal settings (MONGO_HOST, MONGO_PORT, MONGO_REPLICASET_NAME, SEFARIA_DB, SEFARIA_DB_USER,
SEFARIA_DB_PASSWORD from sefaria/local_settings.py) unless --mongo-uri / --db (or the MARKUP_CENSUS_MONGO_URI and
MARKUP_CENSUS_DB environment variables) are given. Nothing is ever written to Mongo. Memory is bounded: documents are
streamed one at a time, workers keep only counters and at most --examples examples per reason.
The exit status is 1 when any non-fallback string fails to round-trip.
"""

from __future__ import annotations

import argparse
import json
import multiprocessing
import os
import sys
import time
import urllib.parse
from collections import Counter

from .model import ParsedString
from .parser import dh_pair, parse
from .renderer import render

POINT_STYLES = ("line_break", "image")


def connect(mongo_uri: str | None = None, db_name: str | None = None):
    import pymongo

    mongo_uri = mongo_uri or os.environ.get("MARKUP_CENSUS_MONGO_URI")
    db_name = db_name or os.environ.get("MARKUP_CENSUS_DB")
    timeouts = {"socketTimeoutMS": 300_000, "serverSelectionTimeoutMS": 60_000}
    if mongo_uri:
        return pymongo.MongoClient(mongo_uri, **timeouts)[db_name or "sefaria"]
    from sefaria import settings as s

    user = getattr(s, "SEFARIA_DB_USER", "")
    password = getattr(s, "SEFARIA_DB_PASSWORD", "")
    name = db_name or s.SEFARIA_DB
    if getattr(s, "MONGO_REPLICASET_NAME", None) is None:
        kwargs = {"username": user, "password": password} if user and password else {}
        return pymongo.MongoClient(s.MONGO_HOST, s.MONGO_PORT, **kwargs, **timeouts)[name]
    auth = f"{urllib.parse.quote_plus(user)}:{urllib.parse.quote_plus(password)}@" if user and password else ""
    uri = f"mongodb://{auth}{s.MONGO_HOST}/?ssl=false&readPreference=primaryPreferred&replicaSet={s.MONGO_REPLICASET_NAME}"
    return pymongo.MongoClient(uri, **timeouts)[name]


class Stats:
    def __init__(self, examples: int):
        self.max_examples = examples
        self.c = Counter()
        self.fallback = Counter()
        self.details = Counter()
        self.nested_fallback = Counter()
        self.styles = Counter()
        self.markers = Counter()
        self.flags = Counter()
        self.dh_pairs = Counter()
        self.tag_raw = Counter()
        self.attrs_raw = Counter()
        self.raw_runs = Counter()
        self.examples: dict[str, list] = {}
        self.nested_examples: dict[str, list] = {}
        self.failures: list = []
        self.new_flag_examples: dict[str, list] = {}

    def example(self, bucket: dict, key: str, loc: str, html: str):
        lst = bucket.setdefault(key, [])
        if len(lst) < self.max_examples:
            lst.append([loc, html[:300]])

    def merge(self, o: dict):
        for name in (
            "c",
            "fallback",
            "details",
            "nested_fallback",
            "styles",
            "markers",
            "flags",
            "dh_pairs",
            "tag_raw",
            "attrs_raw",
            "raw_runs",
        ):
            getattr(self, name).update(o[name])
        for bucket_name in ("examples", "nested_examples", "new_flag_examples"):
            mine = getattr(self, bucket_name)
            for k, v in o[bucket_name].items():
                lst = mine.setdefault(k, [])
                lst.extend(v[: max(0, self.max_examples - len(lst))])
        self.failures.extend(o["failures"][:20])

    def dump(self) -> dict:
        return {k: (dict(v) if isinstance(v, Counter) else v) for k, v in self.__dict__.items() if k != "max_examples"}


def _walk(x, path=""):
    if isinstance(x, str):
        yield path, x
    elif isinstance(x, list):
        for i, y in enumerate(x):
            yield from _walk(y, f"{path}[{i}]")
    elif isinstance(x, dict):
        for k, y in x.items():
            yield from _walk(y, f"{path}/{k}")


def _walk_flagged(x, node, path=""):
    """Like _walk but yields (path, string, is_commentary_candidate) using the index schema's per-node flag."""
    if isinstance(x, dict):
        children = {c.get("key"): c for c in (node or {}).get("nodes", [])}
        for k, y in x.items():
            child = children.get(k) or children.get("default") if k in ("", "default") else children.get(k)
            yield from _walk_flagged(y, child, f"{path}/{k}")
    elif isinstance(x, list):
        for i, y in enumerate(x):
            yield from _walk_flagged(y, node, f"{path}[{i}]")
    elif isinstance(x, str):
        yield path, x, bool(node and node.get("isSegmentLevelDiburHamatchil"))


def _check_rows(p: ParsedString) -> str | None:
    n = len(p.plain_text)
    for s in p.styles:
        if not (0 <= s.char_start <= s.char_end <= n):
            return f"style offsets {s}"
        if s.style in POINT_STYLES and s.char_end != s.char_start:
            return "point style with range"
    for m in p.markers:
        if not (0 <= m.char_start <= m.char_end <= n):
            return f"marker offsets {m}"
    for f in p.footnotes:
        if not (0 <= f.char_start <= n) or (f.marker_label is None and f.body is None):
            return f"footnote {f}"
    return None


def _count(st: Stats, p: ParsedString, loc: str, html: str, nested: bool):
    if p.raw_html is not None:
        key = f"{'body:' if nested else ''}{p.raw_html_reason}|{next((f.detail for f in p.flags if f.code.startswith('fallback_')), '')[:30]}"
        if key in st.details or len(st.details) < 5000:
            st.details[key] += 1
        html = html or p.raw_html
        (st.nested_fallback if nested else st.fallback)[p.raw_html_reason] += 1
        st.example(st.nested_examples if nested else st.examples, p.raw_html_reason, loc, html)
        return
    if nested:
        st.c["footnote_body_strings"] += 1
    for s in p.styles:
        st.styles[s.style] += 1
        if s.tag_raw is not None:
            st.tag_raw[f"{s.style}:{s.tag_raw}"] += 1
        if s.html_attrs_raw is not None:
            if s.style == "raw_run":
                st.raw_runs[s.html_attrs_raw] += 1
            else:
                st.attrs_raw[s.style] += 1
                st.example(st.nested_examples, "attrs_raw:" + s.style, loc, s.html_attrs_raw)
        if s.is_unclosed:
            st.c["styles_unclosed"] += 1
    for m in p.markers:
        st.markers[m.kind] += 1
        if m.html_attrs_raw is not None:
            st.attrs_raw["marker:" + m.kind] += 1
    for f in p.footnotes:
        st.c["footnote_rows"] += 1
        if f.body is None:
            st.c["footnote_marker_only"] += 1
            if f.html_attrs_raw is not None and not f.html_attrs_raw.startswith("{"):
                st.c["footnote_end_footnote"] += 1
        elif f.marker_label is None:
            st.c["footnote_body_only"] += 1
        else:
            st.c["footnote_pair"] += 1
        if f.html_attrs_raw is not None and f.html_attrs_raw.startswith("{"):
            st.c["footnote_attrs_raw_json"] += 1
        if f.body is not None:
            _count(st, f.body, loc + "#fn", "", True)
    if p.dibbur_hamatchil is not None:
        st.c["dh_split"] += 1
        st.dh_pairs[repr((p.dh_close, p.dh_separator))] += 1
    for fl in p.flags:
        st.flags[fl.code] += 1
        if not fl.code.startswith("fallback_"):
            st.example(st.new_flag_examples, fl.code, loc, f"{fl.detail} | {html[:150]}")


def process_version(doc: dict, index_schema: dict | None, st: Stats):
    base = f"{doc.get('title')} / {doc.get('versionTitle')} / {doc.get('language')}"
    chapter = doc.get("chapter")
    schema = index_schema or {}
    items = list(_walk_flagged(chapter, schema if "nodes" in schema else schema, ""))
    # a simple (non-complex) text has the flag on the schema root; _walk_flagged passes the node down
    pairs = Counter()
    for _, html, cand in items:
        if cand and html:
            pr = dh_pair(html)
            if pr:
                pairs[pr] += 1
    rules = None
    if pairs:
        from .model import EditionRules

        (close, sep), _ = pairs.most_common(1)[0]
        rules = EditionRules(close, sep)
    for path, html, cand in items:
        if not html:
            continue
        st.c["strings"] += 1
        loc = base + " " + path
        p = parse(html, is_commentary_candidate=cand, edition_rules=rules)
        try:
            ok = render(p) == html
            bad = None if ok else "render != source"
            if ok:
                bad = _check_rows(p)
        except Exception as exc:
            bad = f"render raised {exc!r}"
        if bad:
            st.failures.append([loc, bad, html[:300]])
            continue
        if p.raw_html is None:
            st.c["exact_roundtrip"] += 1
        if cand:
            st.c["candidate_strings"] += 1
            if html.startswith("<b>") and p.dibbur_hamatchil is None:
                st.c["candidate_bold_start_unsplit"] += 1
        _count(st, p, loc, html, False)


def _schema_for(db, cache: dict, title: str):
    if title not in cache:
        if len(cache) > 2000:
            cache.clear()
        ix = db.index.find_one({"title": title}, {"schema": 1})
        cache[title] = (ix or {}).get("schema")
    return cache[title]


def worker(task):
    ids, examples, mongo_uri, db_name = task
    global _DB
    if "_DB" not in globals() or _DB is None:
        _DB = connect(mongo_uri, db_name)
    st = Stats(examples)
    cache: dict = {}
    for _id in ids:
        doc = _DB.texts.find_one({"_id": _id})
        if not doc:
            continue
        process_version(doc, _schema_for(_DB, cache, doc.get("title")), st)
        st.c["versions"] += 1
    return st.dump()


_DB = None


def run(args) -> Stats:
    db = connect(args.mongo_uri, args.db)
    ids = [d["_id"] for d in db.texts.find({}, {"_id": 1})]
    if args.limit:
        ids = ids[: args.limit]
    batch = args.batch
    tasks = [(ids[i : i + batch], args.examples, args.mongo_uri, args.db) for i in range(0, len(ids), batch)]
    total = Stats(args.examples)
    started = time.time()
    done = 0
    with multiprocessing.Pool(args.workers) as pool:
        for res in pool.imap_unordered(worker, tasks):
            total.merge(res)
            done += len(tasks[0][0]) if False else 0
            done += res["c"].get("versions", 0)
            sys.stderr.write(
                f"[{time.time() - started:7.0f}s] versions {done}/{len(ids)}  strings {total.c['strings']:,}  "
                f"fallbacks {sum(total.fallback.values()):,}  failures {len(total.failures)}\n"
            )
            sys.stderr.flush()
    total.c["seconds"] = round(time.time() - started, 1)
    return total


def fmt(n):
    return f"{n:,}"


def build_report(t: Stats) -> str:
    n = t.c["strings"]
    fb = sum(t.fallback.values())
    L = []
    L.append("# Markup census: parse and render over every string in `texts`\n")
    L.append(f"Generated by `text_model/markup/census.py`. Read-only on Mongo. Time: {t.c['seconds']} s.\n")
    L.append("## Totals\n")
    L.append("| | count |\n|---|---|")
    L.append(f"| versions | {fmt(t.c['versions'])} |")
    L.append(f"| non-empty strings | {fmt(n)} |")
    L.append(f"| exact round trips, structured (no raw_html) | {fmt(t.c['exact_roundtrip'])} |")
    L.append(f"| raw_html fallbacks (top-level strings) | {fmt(fb)} ({100 * fb / max(n, 1):.4f}%) |")
    L.append(f"| non-round-tripping results (must be 0) | {len(t.failures)} |")
    L.append(f"| footnote body strings parsed structurally | {fmt(t.c['footnote_body_strings'])} |")
    L.append(f"| footnote body strings that fell back to raw_html | {fmt(sum(t.nested_fallback.values()))} |")
    L.append(f"| strings with a dibbur hamatchil split | {fmt(t.c['dh_split'])} |")
    L.append(f"| strings under a segment-level DH node | {fmt(t.c['candidate_strings'])} |")
    L.append(f"| of those, bold-start but left unsplit | {fmt(t.c['candidate_bold_start_unsplit'])} |")
    L.append("")
    L.append("## Fallbacks by reason (top-level strings)\n")
    L.append("| reason | strings |\n|---|---|")
    for k, v in t.fallback.most_common():
        L.append(f"| `{k}` | {fmt(v)} |")
    for k, v in t.fallback.most_common():
        L.append(f"\n### `{k}` examples\n")
        for loc, h in t.examples.get(k, []):
            L.append(f"* `{loc}`: `{h!r}`")
    L.append("\n## Fallbacks inside footnote bodies\n")
    L.append("| reason | body strings |\n|---|---|")
    for k, v in t.nested_fallback.most_common():
        L.append(f"| `{k}` | {fmt(v)} |")
    for k, v in t.nested_fallback.most_common():
        L.append(f"\n### `{k}` (body) examples\n")
        for loc, h in t.nested_examples.get(k, []):
            L.append(f"* `{loc}`: `{h!r}`")
    L.append("\n## Most common fallback details\n\n| reason | detail | strings |\n|---|---|---|")
    for k, v in t.details.most_common(40):
        reason, _, detail = k.partition("|")
        L.append(f"| `{reason}` | `{detail!r}` | {fmt(v)} |")
    L.append("\n## Rows produced\n")
    L.append("### string_style by style\n\n| style | rows |\n|---|---|")
    for k, v in sorted(t.styles.items(), key=lambda kv: -kv[1]):
        L.append(f"| `{k}` | {fmt(v)} |")
    L.append(f"| **total** | {fmt(sum(t.styles.values()))} |")
    L.append("\n### string_footnote\n\n| | rows |\n|---|---|")
    for k in ("footnote_rows", "footnote_pair", "footnote_body_only", "footnote_marker_only", "footnote_end_footnote"):
        L.append(f"| {k} | {fmt(t.c[k])} |")
    L.append(f"| html_attrs_raw as JSON (non-canonical sup/i attributes) | {fmt(t.c['footnote_attrs_raw_json'])} |")
    L.append("\n### string_marker by kind\n\n| kind | rows |\n|---|---|")
    for k, v in sorted(t.markers.items(), key=lambda kv: -kv[1]):
        L.append(f"| `{k}` | {fmt(v)} |")
    L.append("\n### Rows that carry source spelling\n\n| | count |\n|---|---|")
    L.append(f"| styles with is_unclosed | {fmt(t.c['styles_unclosed'])} |")
    for k, v in sorted(t.tag_raw.items(), key=lambda kv: -kv[1]):
        L.append(f"| tag_raw `{k}` | {fmt(v)} |")
    for k, v in sorted(t.attrs_raw.items(), key=lambda kv: -kv[1]):
        L.append(f"| html_attrs_raw on `{k}` | {fmt(v)} |")
    L.append("\n### raw_run source runs\n\n| source | rows |\n|---|---|")
    for k, v in t.raw_runs.most_common(25):
        L.append(f"| `{k}` | {fmt(v)} |")
    L.append("\n### Dibbur hamatchil splits by (close, separator) pair actually used\n\n| pair | strings |\n|---|---|")
    for k, v in t.dh_pairs.most_common(25):
        L.append(f"| `{k}` | {fmt(v)} |")
    L.append("\n## Flags (things the parser did not recognise or had to work around)\n")
    L.append("| code | occurrences |\n|---|---|")
    for k, v in t.flags.most_common():
        L.append(f"| `{k}` | {fmt(v)} |")
    for k, exs in t.new_flag_examples.items():
        L.append(f"\n### flag `{k}` examples\n")
        for loc, h in exs:
            L.append(f"* `{loc}`: `{h!r}`")
    if t.failures:
        L.append("\n## FAILURES (round trip broken)\n")
        for loc, why, h in t.failures:
            L.append(f"* `{loc}`: {why}: `{h!r}`")
    return "\n".join(L) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--batch", type=int, default=10, help="versions per task")
    ap.add_argument("--limit", type=int, default=0, help="only the first N versions (smoke test)")
    ap.add_argument("--examples", type=int, default=5)
    ap.add_argument("--mongo-uri")
    ap.add_argument("--db")
    ap.add_argument("--report", help="write the markdown report here")
    ap.add_argument("--json", help="write raw counters here")
    args = ap.parse_args(argv)
    total = run(args)
    report = build_report(total)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            fh.write(report)
    else:
        sys.stdout.write(report)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(total.dump(), fh, ensure_ascii=False, indent=1)
    return 1 if total.failures else 0


if __name__ == "__main__":
    sys.exit(main())
