"""
Full path. Enqueue one linker job per Jastrow dictionary segment on the cauldron's celery queue.

Needed because the linker has never run over Jastrow's dictionary entries (only its preface and
abbreviation lists), so there is no stored linker_output to compare against. Follows the
"Dictionary -> Cauldron -> Linker Run" runbook in the wiki:
  - Ref.all_segment_refs() does not fan out across a DictionaryNode, so walk the entries ourselves.
  - Jobs must carry segment-level refs, or LinkerOutput validation fails silently in the worker.
  - Round-trip every ref through Ref() first; trim the Ref cache periodically; checkpoint progress.

Run it on the cauldron web pod (detached, see the runbook). Dry run by default.

Usage:
  python enqueue_jastrow_linking.py --limit 5                      # show what would be queued
  python enqueue_jastrow_linking.py --apply --limit 5              # smoke test
  python enqueue_jastrow_linking.py --apply --checkpoint /tmp/jastrow_ckpt.txt
  python enqueue_jastrow_linking.py --apply --missing-only         # re-queue segments with no linker_output
"""

import argparse
import os

import django

django.setup()

from sefaria.helper.linker.tasks import LinkingArgs, enqueue_linking_chain  # noqa: E402
from sefaria.model import LexiconEntrySet, Ref  # noqa: E402
from sefaria.system.database import db  # noqa: E402

LEXICON = "Jastrow Dictionary"
INDEX_TITLE = "Jastrow"
VERSION_TITLE = "London, Luzac, 1903"
LANG = "en"


def iter_segments(headwords: set[str] | None):
    """Yield (segment tref, segment text) for every Jastrow entry, or only for `headwords`."""
    query = {"parent_lexicon": LEXICON}
    if headwords:
        query["headword"] = {"$in": sorted(headwords)}
    for entry in LexiconEntrySet(query, sort=[("headword", 1)]):
        tref = f"{INDEX_TITLE}, {entry.headword}"
        try:
            oref = Ref(tref)
            segment_refs = oref.all_segment_refs()
            texts = oref.text(LANG, VERSION_TITLE).text
        except Exception as e:  # unparseable headwords (-, (...), ;, #) per the runbook
            yield tref, None, f"bad ref: {e}"
            continue
        if isinstance(texts, str):
            texts = [texts]
        if len(texts) != len(segment_refs):
            yield tref, None, f"{len(segment_refs)} segment refs but {len(texts)} texts"
            continue
        for seg_ref, text in zip(segment_refs, texts):
            seg_tref = seg_ref.normal()
            try:
                Ref(seg_tref)
            except Exception as e:
                yield seg_tref, None, f"segment ref does not round-trip: {e}"
                continue
            yield seg_tref, text, None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="actually enqueue (default: dry run)")
    parser.add_argument("--limit", type=int, help="stop after this many segments")
    parser.add_argument("--checkpoint", help="file of already-enqueued segment refs, appended as we go")
    parser.add_argument("--missing-only", action="store_true", help="skip segments that already have linker_output")
    parser.add_argument("--headwords", help="only these headwords, separated by |")
    args = parser.parse_args()

    done = set()
    if args.checkpoint and os.path.exists(args.checkpoint):
        with open(args.checkpoint, encoding="utf-8") as fin:
            done = {line.rstrip("\n") for line in fin}
    ckpt = open(args.checkpoint, "a", encoding="utf-8") if args.checkpoint and args.apply else None

    headwords = set(args.headwords.split("|")) if args.headwords else None
    queued = skipped = bad = empty = 0
    for i, (tref, text, error) in enumerate(iter_segments(headwords)):
        if args.limit and queued >= args.limit:
            break
        if i and i % 500 == 0:
            Ref.clear_cache()  # the enqueue loop otherwise snowballs memory (runbook)
            print(f"... {i} segments seen, {queued} queued", flush=True)
        if error:
            bad += 1
            print(f"SKIP {tref}: {error}")
            continue
        if not text or not text.strip() or text.lstrip().startswith("<img"):
            empty += 1
            continue
        if tref in done or (args.missing_only and db.linker_output.find_one({"ref": tref, "language": LANG})):
            skipped += 1
            continue
        if args.apply:
            enqueue_linking_chain(LinkingArgs(ref=tref, text=text, lang=LANG, vtitle=VERSION_TITLE), store_result=False)
            if ckpt:
                ckpt.write(tref + "\n")
                ckpt.flush()
        elif queued < 5:
            print(f"would queue {tref}: {text[:80]!r}")
        queued += 1

    if ckpt:
        ckpt.close()
    verb = "queued" if args.apply else "would queue"
    print(f"{verb} {queued}; skipped {skipped} done/linked; {empty} empty; {bad} bad refs")


if __name__ == "__main__":
    main()
