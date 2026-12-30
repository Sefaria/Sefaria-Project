"""When a saved sheet is sent to the LLM worker for scoring. Mongo, Redis and Celery are replaced by mocks."""

from unittest.mock import patch

import pytest
from django.core.cache import cache

from sefaria.helper.llm import sheet_scoring
from sefaria.helper.llm.sheet_scoring import get_scored_content_hash, needs_scoring
from sefaria.helper.llm.tasks import sheet_scoring as tasks

QUEUES = {"llm": "test-llm", "tasks": "test-tasks"}


def make_sheet(**kwargs):
    return {
        "id": 1,
        "status": "public",
        "title": "Title",
        "expandedRefs": ["Genesis 1:1"],
        "sources": [{"ref": "Genesis 1:1", "node": 1}],
        "dateModified": "2026-12-01T10:00:00.000000",
        **kwargs,
    }


def make_scored_sheet(**kwargs):
    sheet = make_sheet()
    scoring = {"sheet": {"creativity_score": 0.5}, "content_hash": get_scored_content_hash(sheet)}
    return {**sheet, "llm_scoring": scoring, **kwargs}


@pytest.mark.parametrize(
    ("sheet", "expected"),
    [
        (make_sheet(), True),
        (make_sheet(status="unlisted"), False),
        (make_sheet(expandedRefs=[]), False),
        (make_scored_sheet(), False),
        (make_scored_sheet(dateModified="2027-01-01T00:00:00", views=9), False),
        (make_scored_sheet(title="New title"), True),
        (make_scored_sheet(sources=[{"outsideText": "New", "node": 1}]), True),
    ],
)
def test_needs_scoring(sheet, expected):
    assert needs_scoring(sheet) is expected


def test_order_of_expanded_refs_does_not_matter():
    refs = ["Genesis 1:1", "Genesis 1:2", "Exodus 3:4"]
    scoring = {
        "sheet": {"creativity_score": 0.5},
        "content_hash": get_scored_content_hash(make_sheet(expandedRefs=refs)),
    }
    assert not needs_scoring(make_sheet(expandedRefs=refs[::-1], llm_scoring=scoring))
    assert needs_scoring(make_sheet(expandedRefs=refs[:2], llm_scoring=scoring))


# dateModified is in the server's time zone (Halifax, UTC-4 in December), processed_datetime is in UTC
@pytest.mark.parametrize(("processed", "expected"), [("2026-12-01 13:59:59.1", True), ("2026-12-01 14:00:01.1", False)])
def test_sheets_scored_before_hashes_are_compared_by_date(processed, expected):
    scoring = {"sheet": {"creativity_score": 0.5}, "processed_datetime": processed}
    assert needs_scoring(make_sheet(llm_scoring=scoring)) is expected


@pytest.fixture
def local_cache(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def queues():
    with patch.object(tasks, "CELERY_QUEUES", QUEUES):
        yield


@pytest.fixture
def apply_async():
    with patch.object(tasks.score_sheet_if_changed, "apply_async") as mock:
        yield mock


def test_repeated_saves_queue_one_task_with_only_the_id(local_cache, queues, apply_async):
    for _ in range(3):
        tasks.queue_sheet_scoring(1)
    apply_async.assert_called_once_with(args=(1,), countdown=tasks.SCORING_DELAY_SECONDS, queue="test-tasks")


def test_a_failure_to_queue_does_not_block_the_next_save(local_cache, queues, apply_async):
    apply_async.side_effect = ConnectionError
    with pytest.raises(ConnectionError):
        tasks.queue_sheet_scoring(1)
    apply_async.side_effect = None
    tasks.queue_sheet_scoring(1)
    assert apply_async.call_count == 2


def test_nothing_is_queued_without_an_llm_queue(local_cache, apply_async):
    with patch.object(tasks, "CELERY_QUEUES", {"tasks": "test-tasks", "llm": ""}):
        tasks.queue_sheet_scoring(1)
    apply_async.assert_not_called()


def test_a_save_after_the_task_ran_queues_again(local_cache, queues, apply_async):
    tasks.queue_sheet_scoring(1)
    with patch.object(tasks, "db") as db:
        db.sheets.find_one.return_value = None
        tasks.score_sheet_if_changed(1)
    tasks.queue_sheet_scoring(1)
    assert apply_async.call_count == 2


@pytest.mark.parametrize(
    ("sheet", "queue_length", "sent"),
    [
        (make_sheet(), 0, True),
        (make_sheet(), tasks.MAX_LLM_QUEUE_LENGTH, False),
        (make_scored_sheet(), 0, False),
        (None, 0, False),
    ],
)
def test_score_sheet_if_changed(local_cache, queues, sheet, queue_length, sent):
    with (
        patch.object(tasks, "db") as db,
        patch.object(tasks, "get_redis_client") as get_redis_client,
        patch.object(tasks, "generate_and_save_sheet_scoring") as send,
    ):
        db.sheets.find_one.return_value = sheet
        get_redis_client.return_value.llen.return_value = queue_length
        tasks.score_sheet_if_changed(1)
    assert send.called is sent


def test_the_sent_hash_is_saved_with_the_score(queues):
    sheet = make_sheet()
    with patch.object(tasks, "signature"), patch.object(tasks.save_sheet_scoring, "s") as save_signature:
        tasks.generate_and_save_sheet_scoring(sheet)
    content_hash = save_signature.call_args.kwargs["content_hash"]

    output = {
        "sheet_id": "1",
        "processed_datetime": "2026-12-01 11:00:00",
        "language": "en",
        "title_interest_level": 1,
        "title_interest_reason": "",
        "creativity_score": 0.5,
        "ref_levels": {},
        "ref_scores": {},
        "request_status": 1,
        "request_status_message": "",
    }
    with patch.object(sheet_scoring, "db") as db:
        tasks.save_sheet_scoring(output, content_hash=content_hash)
    saved = db.sheets.update_one.call_args.args[1]["$set"]
    assert saved["llm_scoring.content_hash"] == get_scored_content_hash(sheet)
