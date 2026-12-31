"""Compare two export directories file by file (JSON). Prints per-file difference paths, summarised."""

import json
import os
import sys
from collections import Counter

a_dir, b_dir = sys.argv[1], sys.argv[2]
a_files, b_files = set(os.listdir(a_dir)), set(os.listdir(b_dir))
print(
    "files:",
    len(a_files),
    len(b_files),
    "only mongo:",
    sorted(a_files - b_files)[:20],
    "only postgres:",
    sorted(b_files - a_files)[:20],
)


ORDER = Counter()


def _key(item):
    if isinstance(item, dict) and "versionTitle" in item:
        return ("v", item.get("versionTitle"), item.get("language"))
    if isinstance(item, dict) and "sourceRef" in item:
        return ("l", item.get("sourceRef"), item.get("category") or "", bool(item.get("sourceHasEn")))
    return None


def diff(a, b, path, out):
    if isinstance(a, list) and isinstance(b, list) and a and b and all(_key(x) for x in a) and all(_key(x) for x in b):
        # lists of versions / of a segment's links: compared as sets of items, the order reported apart
        if [_key(x) for x in a] != [_key(x) for x in b]:
            import re as _re

            ORDER[_re.sub(r"\[\d+\]", "[]", _re.sub(r"sections\.[^.\[]+", "sections.<ref>", path)) + " (order)"] += 1
        a, b = sorted(a, key=_key), sorted(b, key=_key)
    if type(a) is not type(b):
        out.append((path, repr(a)[:120], repr(b)[:120]))
    elif isinstance(a, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append((f"{path}.{k}", "<absent>", repr(b[k])[:120]))
            elif k not in b:
                out.append((f"{path}.{k}", repr(a[k])[:120], "<absent>"))
            else:
                diff(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append((f"{path}[len]", len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, f"{path}[{i}]", out)
    elif a != b:
        out.append((path, repr(a)[:120], repr(b)[:120]))


same, differing = 0, 0
kinds = Counter()
examples = {}
for name in sorted(a_files & b_files):
    with open(os.path.join(a_dir, name)) as f:
        a = json.load(f)
    with open(os.path.join(b_dir, name)) as f:
        b = json.load(f)
    out = []
    diff(a, b, "", out)
    if not out:
        same += 1
        continue
    differing += 1
    for path, x, y in out:
        import re

        kind = re.sub(r"\[\d+\]", "[]", path)
        kind = re.sub(r"sections\.[^.\[]+", "sections.<ref>", kind)
        kinds[kind] += 1
        examples.setdefault(kind, (name, path, x, y))
print("identical files:", same, "differing files:", differing)
for kind, n in kinds.most_common(60):
    name, path, x, y = examples[kind]
    print(f"{n:6d}  {kind}\n          e.g. {name} {path}\n            mongo:    {x}\n            postgres: {y}")
print("order-only differences (lists compared as sets):")
for kind, n in ORDER.most_common():
    print(f"{n:6d}  {kind}")
