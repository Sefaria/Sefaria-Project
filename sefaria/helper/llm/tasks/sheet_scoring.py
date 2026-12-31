"""
Sheet scoring task for the LLM server

Saving a public sheet calls `queue_sheet_scoring`, which sends only the sheet id, and only once per
SCORING_DELAY_SECONDS. When the delay is over, `score_sheet_if_changed` reads the sheet and sends it to
the LLM worker if its content changed since it was last scored.
"""

from dataclasses import asdict
from typing import Any

import structlog
from celery import signature
from django.core.cache import cache
from sefaria_llm_interface.sheet_scoring import SheetScoringOutput

from sefaria.celery_setup.app import app, redis_config, sentinel_config
from sefaria.helper.llm.sheet_scoring import (
    get_scored_content_hash,
    make_sheet_scoring_input,
    needs_scoring,
    save_sheet_scoring_output,
)
from sefaria.settings import CELERY_QUEUES
from sefaria.system.database import db
from sefaria.system.redis_sentinel import get_redis_client

logger = structlog.get_logger(__name__)

# Must stay below the broker's visibility timeout (1 hour by default), or Redis redelivers the waiting task.
SCORING_DELAY_SECONDS = 30 * 60
# Each message holds a whole sheet and never expires, so without a limit an LLM worker that is down fills Redis.
MAX_LLM_QUEUE_LENGTH = 500


@app.task(name="web.save_sheets_score", ignore_result=True)
def save_sheet_scoring(raw_output: dict, content_hash: str | None = None):
    output = SheetScoringOutput(**raw_output)
    save_sheet_scoring_output(output, content_hash)


def _pending_key(sheet_id: int) -> str:
    return f"sheet_scoring_pending:{sheet_id}"


def queue_sheet_scoring(sheet_id: int) -> None:
    """Score this sheet after SCORING_DELAY_SECONDS. Further calls during the delay do nothing."""
    tasks_queue = CELERY_QUEUES.get("tasks")
    if not (CELERY_QUEUES.get("llm") and tasks_queue):  # development environment without tasks pod and llm pod
        return
    if not cache.add(_pending_key(sheet_id), 1, SCORING_DELAY_SECONDS):
        return
    try:
        score_sheet_if_changed.apply_async(args=(sheet_id,), countdown=SCORING_DELAY_SECONDS, queue=tasks_queue)
    except Exception:
        cache.delete(_pending_key(sheet_id))  # nothing was queued, so let the next save try again
        raise


@app.task(name="web.score_sheet_if_changed", ignore_result=True)
def score_sheet_if_changed(sheet_id: int) -> None:
    cache.delete(_pending_key(sheet_id))  # before reading the sheet, so a later save queues a new task
    sheet = db.sheets.find_one({"id": sheet_id})
    if not sheet or not needs_scoring(sheet):
        return
    if is_llm_queue_full():
        logger.error("LLM queue is full, sheet not sent for scoring", sheet_id=sheet_id, limit=MAX_LLM_QUEUE_LENGTH)
        return
    generate_and_save_sheet_scoring(sheet)


def is_llm_queue_full(limit: int = MAX_LLM_QUEUE_LENGTH) -> bool:
    client = get_redis_client(redis_config, sentinel_config, redis_config.broker_db_num)
    return client.llen(CELERY_QUEUES["llm"]) >= limit


def generate_and_save_sheet_scoring(sheet_content: dict[str, Any]) -> object:
    llm_queue = CELERY_QUEUES.get("llm")
    tasks_queue = CELERY_QUEUES.get("tasks")
    if not (llm_queue and tasks_queue):  # development environment without tasks pod and llm pod
        return None
    sheet_scoring_input = make_sheet_scoring_input(sheet_content)
    generate_signature = signature("llm.score_sheet", args=(asdict(sheet_scoring_input),), queue=llm_queue)
    save_signature = save_sheet_scoring.s(content_hash=get_scored_content_hash(sheet_content)).set(queue=tasks_queue)
    chain = generate_signature | save_signature
    return chain()
