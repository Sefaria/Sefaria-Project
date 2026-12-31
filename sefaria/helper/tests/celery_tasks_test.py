"""The Celery worker must know every task that is sent to it, or it discards the message."""

from sefaria.celery_setup.app import app


def test_the_worker_imports_all_llm_task_modules():
    app.loader.import_default_modules()
    assert {"web.save_topic_prompts", "web.save_sheets_score", "web.score_sheet_if_changed"} <= set(app.tasks)
