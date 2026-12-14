"""
Compare two outputs of replay_linker_output.py (stored or replay mode) citation by citation.

Citations are matched by (segment ref, citation text, occurrence), so outputs whose char offsets
differ (e.g. a replay that used a synthetic text) still line up.

Prints a before -> after transition table and writes every changed citation to a CSV for spot checks.

Usage:
  python diff_linker_results.py before.jsonl after.jsonl --changes changes.csv --examples 5
"""

import argparse
import csv
import json
from collections import Counter, defaultdict


def load(path: str) -> dict:
    out = {}
    with open(path, encoding="utf-8") as fin:
        for line in fin:
            row = json.loads(line)
            seen = Counter()
            for c in row["citations"]:
                key = (row["ref"], c["text"], seen[c["text"]])
                seen[c["text"]] += 1
                out[key] = c
    return out


def describe(c: dict | None) -> str:
    if c is None:
        return "absent"
    return c["status"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("--changes", default="changes.csv")
    parser.add_argument("--examples", type=int, default=5, help="examples to print per transition")
    args = parser.parse_args()

    before, after = load(args.before), load(args.after)
    keys = sorted(set(before) | set(after))
    totals_before = Counter(describe(before.get(k)) for k in keys if k in before)
    totals_after = Counter(describe(after.get(k)) for k in keys if k in after)

    transitions = Counter()
    examples = defaultdict(list)
    changed = []
    for key in keys:
        b, a = before.get(key), after.get(key)
        sb, sa = describe(b), describe(a)
        refs_b, refs_a = (b or {}).get("refs", []), (a or {}).get("refs", [])
        if sb == sa and refs_b == refs_a:
            continue
        label = f"{sb} -> {sa}" if sb != sa else f"{sb} -> {sa} (different refs)"
        transitions[label] += 1
        changed.append(
            {
                "ref": key[0],
                "citation": key[1],
                "before": sb,
                "after": sa,
                "refs_before": "|".join(refs_b),
                "refs_after": "|".join(refs_a),
            }
        )
        if len(examples[label]) < args.examples:
            examples[label].append(f"  {key[0]} | {key[1]!r}: {refs_b} -> {refs_a}")

    print(f"citations: {len(before)} before, {len(after)} after")
    for status in ("resolved", "ambiguous", "failed", "category"):
        print(f"  {status:10} {totals_before[status]:7} -> {totals_after[status]:7}")
    print(f"\nchanged: {len(changed)}")
    for label, n in transitions.most_common():
        print(f"{n:7}  {label}")
        print("\n".join(examples[label]))

    if changed:
        with open(args.changes, "w", newline="", encoding="utf-8") as fout:
            writer = csv.DictWriter(fout, fieldnames=list(changed[0].keys()))
            writer.writeheader()
            writer.writerows(changed)
        print(f"\nall changes -> {args.changes}")


if __name__ == "__main__":
    main()
