"""
Send public sheets that have no score, or that changed since they were scored, to the LLM worker.

    python scripts/score_all_published_sheets.py --dry-run     # only count them
    python scripts/score_all_published_sheets.py --limit 50    # score the 50 newest ones
    python scripts/score_all_published_sheets.py --rescore     # all public sheets, scored or not

Waits whenever the LLM queue is long, so it can run over any number of sheets without filling Redis.
"""

import argparse
import time

import django

django.setup()
from tqdm import tqdm

from sefaria.helper.llm.sheet_scoring import needs_scoring
from sefaria.helper.llm.tasks.sheet_scoring import generate_and_save_sheet_scoring, is_llm_queue_full
from sefaria.system.database import db

FIELDS = ("id", "status", "title", "expandedRefs", "sources", "dateModified", "llm_scoring")
QUEUE_FULL_WAIT_SECONDS = 30
# Below MAX_LLM_QUEUE_LENGTH, to leave room for sheets that are edited while this runs
MAX_QUEUE_LENGTH = 300


def score_all_sheets(rescore=False, limit=None, dry_run=False):
    # Sheets are read one by one: waiting for the queue would outlive a cursor
    sheet_ids = [s["id"] for s in db.sheets.find({"status": "public"}, {"id": 1}).sort("id", -1)]
    count = 0
    for sheet_id in tqdm(sheet_ids, desc="Scoring sheets"):
        if limit is not None and count >= limit:
            break
        sheet = db.sheets.find_one({"id": sheet_id}, dict.fromkeys(FIELDS, 1))
        if not sheet or not sheet.get("expandedRefs") or not (rescore or needs_scoring(sheet)):
            continue
        count += 1
        if dry_run:
            continue
        while is_llm_queue_full(MAX_QUEUE_LENGTH):
            time.sleep(QUEUE_FULL_WAIT_SECONDS)
        generate_and_save_sheet_scoring(sheet)
    print(f"{'To score' if dry_run else 'Sent for scoring'}: {count}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--rescore", action="store_true", help="also score sheets that did not change")
    parser.add_argument("--limit", type=int, help="stop after this many sheets")
    parser.add_argument("--dry-run", action="store_true", help="count the sheets, send nothing")
    args = parser.parse_args()
    score_all_sheets(args.rescore, args.limit, args.dry_run)
