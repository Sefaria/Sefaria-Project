from unittest.mock import patch

import pytest

from sefaria.helper.llm.tasks import sheet_scoring

QUEUES = {"llm": "test-llm", "tasks": "test-tasks"}
SHEET = {"id": 1, "status": "public"}


@pytest.fixture
def signature():
    with (
        patch.object(sheet_scoring, "CELERY_QUEUES", QUEUES),
        patch.object(sheet_scoring, "make_sheet_scoring_input"),
        patch.object(sheet_scoring, "asdict", return_value={}),
        patch.object(sheet_scoring, "signature") as mock_signature,
    ):
        yield mock_signature


def test_sends_the_sheet_to_the_llm_queue_when_enabled(settings, signature):
    settings.SHEET_SCORING_ENABLED = True
    sheet_scoring.generate_and_save_sheet_scoring(SHEET)
    signature.assert_called_once_with("llm.score_sheet", args=({},), queue="test-llm")


def test_sends_nothing_when_disabled(settings, signature):
    settings.SHEET_SCORING_ENABLED = False
    assert sheet_scoring.generate_and_save_sheet_scoring(SHEET) is None
    signature.assert_not_called()
