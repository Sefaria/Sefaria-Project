"""Alternative-structure leaves with `includeSections`: their expanded `refs` and `offset` against the version state.

`ArrayMapNode.serialize(expand_refs=True)` (what `Index.contents()` returns) expands a leaf with `includeSections` by
`Ref(wholeRef).split_spanning_ref()`, which ends the first piece at the last segment the VERSION STATE gives for that
section (`sub_array_length(..., until_last_nonempty=True)`). Nothing about these refs is stored: on MongoDB the state is
the stored `vstate` document, which can be out of date with the text; on Postgres it is computed from the text
(complete-model.md Decided 53, rule `availability_stale_stored_state`). This script proves, leaf by leaf, that every
difference between the two backends is that and nothing else:

* `--backend-run stored`: MongoDB, the stored state (what the snapshots recorded);
* `--backend-run recount`: MongoDB, the state recomputed now by VersionState's own code from MongoDB's text;
* `--backend-run pg`: Postgres (run with TEXT_STORAGE_BACKEND=postgres);
* `--compare`: a leaf is explained when stored != pg and recount == pg. The explained leaves are written to
  `sefaria/tests/parity/expected_alt_refs_recount.json`, which expected_differences.py turns into entries of the
  library-wide fingerprints (exact recorded and actual values only); anything else is listed as unexplained.

    ./venv/bin/python scripts/relational_text_model/alt_refs_state_check.py --backend-run stored --out /tmp/a
    ./venv/bin/python scripts/relational_text_model/alt_refs_state_check.py --backend-run recount --out /tmp/a
    TEXT_STORAGE_BACKEND=postgres ./venv/bin/python scripts/relational_text_model/alt_refs_state_check.py \
        --backend-run pg --out /tmp/a
    ./venv/bin/python scripts/relational_text_model/alt_refs_state_check.py --compare --out /tmp/a

Read-only on both stores.
"""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "sefaria.settings")
django.setup()

EXPECTED_FILE = Path(__file__).resolve().parents[2] / "sefaria" / "tests" / "parity" / "expected_alt_refs_recount.json"
SHARDS = 16  # sefaria/model/tests/orm_read_parity_library_test.py


def _shard(title):
    return int(hashlib.sha1(title.encode("utf-8")).hexdigest(), 16) % SHARDS


def _leaves(node, path):
    """(path below `contents`, leaf dict) of every expanded includeSections leaf of an alt-structure tree."""
    for i, child in enumerate(node.get("nodes") or []):
        here = (*path, "nodes", i)
        if child.get("nodeType") == "ArrayMapNode":
            if child.get("includeSections"):
                yield here, child
        else:
            yield from _leaves(child, here)


def collect(mode):
    from sefaria.model import library
    from sefaria.model.text import Ref
    from sefaria.system.database import db

    if mode == "recount":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from check_availability import mongo_recount

        recounts = {}
        original = Ref.get_state_ja

        def get_state_ja(self, lang="all", vstate=None):
            title = self.index.title
            if title not in recounts:
                recounts.clear()  # one index at a time
                recounts[title] = mongo_recount(self.index)
            return original(self, lang, recounts[title])

        Ref.get_state_ja = get_state_ja
    titles = sorted(
        d["title"] for d in db.index.find({"alt_structs": {"$exists": True}}, {"title": 1}) if d["title"] != "Sheet"
    )
    out = {}
    for title in titles:
        try:
            contents = library.get_index(title).contents()
        except Exception as e:  # noqa: BLE001 -- recorded, compared like a value
            out[title] = {"$exception": f"{type(e).__name__}: {e}"}
            continue
        Ref.clear_cache()
        for name, struct in (contents.get("alts") or {}).items():
            for path, leaf in _leaves(struct, ("alts", name)):
                out.setdefault(title, {})[json.dumps(path)] = {"offset": leaf.get("offset"), "refs": leaf.get("refs")}
    return out


def compare(out_dir):
    runs = {m: json.loads((out_dir / f"{m}.json").read_text(encoding="utf-8")) for m in ("stored", "recount", "pg")}
    explained, unexplained, values = [], [], 0
    for title, leaves in runs["stored"].items():
        for key, stored in leaves.items():
            pg = runs["pg"].get(title, {}).get(key)
            if pg == stored:
                continue
            recount = runs["recount"].get(title, {}).get(key)
            path = json.loads(key)
            if recount != pg:
                unexplained.append({"title": title, "path": path, "stored": stored, "recount": recount, "pg": pg})
                continue
            for field in ("offset", "refs"):
                if stored.get(field) != pg.get(field):
                    explained.append(
                        {
                            "subject": f"shard-{_shard(title):02d}-of-{SHARDS}",
                            "path": [title, "contents", "$document", *path, field],
                            "recorded": stored.get(field),
                            "actual": pg.get(field),
                        }
                    )
                    values += (
                        sum(a != b for a, b in zip(stored["refs"], pg["refs"]))
                        + abs(len(stored["refs"]) - len(pg["refs"]))
                        if field == "refs"
                        else 1
                    )
    EXPECTED_FILE.write_text(json.dumps(explained, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    leaves = {(e["path"][0], tuple(e["path"][3:-1])) for e in explained}
    print(
        f"explained by the recomputed state: {len(leaves)} leaves in {len({t for t, _ in leaves})} works, "
        f"{len(explained)} fields, {values} values (refs items and offsets); unexplained: {len(unexplained)}"
    )
    for u in unexplained:
        print("UNEXPLAINED", json.dumps(u, ensure_ascii=False)[:600])
    print(f"written: {EXPECTED_FILE}")
    return 1 if unexplained else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--backend-run", choices=("stored", "recount", "pg"))
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--out", required=True, help="directory for the three runs' JSON")
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.compare:
        sys.exit(compare(out_dir))
    from django.conf import settings

    from sefaria.model.tests.parity_harness import read_only

    on_pg = settings.TEXT_STORAGE_BACKEND == "postgres"
    if (args.backend_run == "pg") != on_pg:
        sys.exit(f"--backend-run {args.backend_run} needs TEXT_STORAGE_BACKEND={'postgres' if not on_pg else 'mongo'}")
    with read_only():
        result = collect(args.backend_run)
    (out_dir / f"{args.backend_run}.json").write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"{args.backend_run}: {sum(len(v) for v in result.values())} leaves in {len(result)} works")


if __name__ == "__main__":
    main()
