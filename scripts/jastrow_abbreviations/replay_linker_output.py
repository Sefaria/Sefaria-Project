"""
Measure. Export or re-resolve the linker's citations for Jastrow, one JSON line per segment.

Modes:
  stored   Export what the linker stored in linker_output (after a real linker run).
  replay   Re-resolve the stored citations with the resolver as it is now, holding NER constant:
           the citation spans and their parts come from linker_output, only resolution re-runs.
           This is the wiki's "linker regression replay" method; it needs no GPU.

With --extra-titles, replay first adds the reviewed abbreviations to the terms in memory only (no DB
write) and rebuilds the resolver, so "before" and "after" can be measured from one DB:

  python replay_linker_output.py --mode replay --out before.jsonl
  python replay_linker_output.py --mode replay --extra-titles mapping.csv --out after.jsonl
  python diff_linker_results.py before.jsonl after.jsonl

Caveat for --extra-titles: the in-memory titles reach the MatchTemplateTrie (book titles), but the
standalone TermMatcher still reads terms from the DB. To measure exactly, import the titles into the
DB (import_term_titles.py) and replay without --extra-titles instead.

Run on a machine or pod with enough memory (the wiki suggests ~8Gi), in batches if needed.
"""

import argparse
import json
import os
import sys
from collections import defaultdict

import django

django.setup()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import linker_key, read_reviewed_rows  # noqa: E402

from sefaria.helper.linker_editor import _normalize_non_unique_term_title  # noqa: E402
from sefaria.model import Ref, library  # noqa: E402
from sefaria.model.linker.ref_resolver import ResolutionThoroughness  # noqa: E402
from sefaria.model.schema import NonUniqueTerm  # noqa: E402
from sefaria.system.database import db  # noqa: E402

LANG = "en"
DEFAULT_REF_REGEX = r"^Jastrow, "
# Stored part types -> NER labels (from the wiki's replay page).
NER_LABELS = {
    "NAMED": "title",
    "NUMBERED": "number",
    "DH": "DH",
    "RANGE_SYMBOL": "range-symbol",
    "RELATIVE": "dir-ibid",
    "IBID": "ibid",
    "NON_CTS": "non-cts",
}


def summarize(spans: list[dict]) -> dict:
    """Collapse the debug spans of one citation (several when ambiguous) into one record."""
    first = spans[0]
    refs = sorted({s["ref"] for s in spans if s.get("ref")})
    if all(s.get("failed") for s in spans) or not refs:
        status = "failed"
    elif any(s.get("ambiguous") for s in spans):
        status = "ambiguous"
    else:
        status = "resolved"
    return {
        "text": first["text"],
        "charRange": first["charRange"],
        "parts": first.get("inputRefParts", []),
        "partTypes": first.get("inputRefPartTypes", []),
        "status": status,
        "refs": refs,
    }


def stored_citations(doc: dict) -> list[dict]:
    by_range = defaultdict(list)
    for span in doc["spans"]:
        if span.get("type") == "citation" and not span.get("deleted"):
            by_range[tuple(span["charRange"])].append(span)
    return [summarize(spans) for _, spans in sorted(by_range.items())]


def add_titles_in_memory(mapping_path: str) -> int:
    count = 0
    for slug, abbreviations in read_reviewed_rows(mapping_path).items():
        term = NonUniqueTerm.init(slug)
        existing = {linker_key(t) for t in term.get_titles(LANG) or []}
        for abbreviation in abbreviations:
            title = _normalize_non_unique_term_title(abbreviation, LANG)
            if title and linker_key(title) not in existing:
                term.add_title(title, LANG)
                existing.add(linker_key(title))
                count += 1
    library.rebuild_linker_resolvers([LANG])
    return count


def build_ner_input(citations: list[dict], segment_text: str | None):
    """Return (text, NER response) for the stored citations, or None if they can't be rebuilt."""
    usable = [c for c in citations if c["parts"] and "RANGE" not in c["partTypes"]]
    if not usable:
        return None
    if segment_text is None or any(segment_text[c["charRange"][0] : c["charRange"][1]] != c["text"] for c in usable):
        # Stored text drifted from the version text: lay the citations out in order in a synthetic text.
        pieces, offset = [], 0
        for c in usable:
            c["charRange"] = [offset, offset + len(c["text"])]
            pieces.append(c["text"])
            offset += len(c["text"]) + 3
        segment_text = " ; ".join(pieces)
    entities = []
    for c in usable:
        parts, cursor = [], 0
        for part_text, part_type in zip(c["parts"], c["partTypes"]):
            start = c["text"].find(part_text, cursor)
            if start < 0 or part_type not in NER_LABELS:
                break
            parts.append({"range": [start, start + len(part_text)], "label": NER_LABELS[part_type]})
            cursor = start + len(part_text)
        else:
            entities.append({"range": c["charRange"], "label": "Citation", "parts": parts})
    return (segment_text, {"entities": entities}) if entities else None


def segment_text(doc: dict) -> str | None:
    try:
        text = Ref(doc["ref"]).text(LANG, doc["versionTitle"]).text
    except Exception:
        return None
    if isinstance(text, list):
        text = text[0] if len(text) == 1 else None
    return text if isinstance(text, str) else None


def replay(doc: dict, linker) -> list[dict]:
    built = build_ner_input(stored_citations(doc), segment_text(doc))
    if not built:
        return []
    text, data = built
    raw_refs, _ = linker._ner._parse_recognize_response(text, data)
    resolved_refs, resolved_cats = linker._bulk_resolve_refs_and_cats(
        raw_refs, Ref(doc["ref"]), ResolutionThoroughness.HIGH
    )
    out = [summarize(r.get_debug_spans()) for r in resolved_refs]
    for cat in resolved_cats:
        out.append(
            {"text": cat.raw_entity.text, "charRange": cat.raw_entity.char_indices, "status": "category", "refs": []}
        )
    return sorted(out, key=lambda c: c["charRange"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["stored", "replay"], required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--ref-regex", default=DEFAULT_REF_REGEX)
    parser.add_argument("--extra-titles", help="reviewed mapping CSV; replay only")
    parser.add_argument("--skip", type=int, default=0, help="skip this many docs (for batching)")
    parser.add_argument("--limit", type=int, help="process at most this many docs")
    args = parser.parse_args()

    linker = None
    if args.mode == "replay":
        linker = library.get_linker(LANG)
        if args.extra_titles:
            print(f"added {add_titles_in_memory(args.extra_titles)} titles in memory")
            linker = library.get_linker(LANG)
    elif args.extra_titles:
        parser.error("--extra-titles only applies to --mode replay")

    query = {"ref": {"$regex": args.ref_regex}, "language": LANG}
    cursor = db.linker_output.find(query).sort("ref", 1).skip(args.skip)
    if args.limit:
        cursor = cursor.limit(args.limit)

    n_docs = n_cits = errors = 0
    with open(args.out, "w", encoding="utf-8") as fout:
        for doc in cursor:
            try:
                citations = stored_citations(doc) if args.mode == "stored" else replay(doc, linker)
            except Exception as e:
                errors += 1
                print(f"ERROR {doc['ref']}: {e!r}")
                continue
            fout.write(json.dumps({"ref": doc["ref"], "citations": citations}, ensure_ascii=False) + "\n")
            n_docs += 1
            n_cits += len(citations)
            if n_docs % 500 == 0:
                print(f"... {n_docs} segments", flush=True)
    print(f"{n_docs} segments, {n_cits} citations, {errors} errors -> {args.out}")


if __name__ == "__main__":
    main()
