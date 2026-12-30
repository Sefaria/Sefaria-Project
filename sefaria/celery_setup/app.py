import structlog
from celery import Celery

from sefaria.celery_setup.config import generate_config_from_env

logger = structlog.get_logger(__name__)

app = Celery("sefaria")
raw_config, redis_config, sentinel_config = generate_config_from_env()
app.conf.update(
    **raw_config,
    result_expires=1800,
    # autodiscover_tasks finds only a module named `tasks`. Here `tasks` is a package whose __init__ can't import its
    # modules, as that would be a circular import, so they are listed.
    imports=("sefaria.helper.llm.tasks.sheet_scoring", "sefaria.helper.llm.tasks.topic_prompts"),
)
app.autodiscover_tasks(
    packages=[
        "sefaria.helper.linker",
        "sefaria.helper.crm",
        "sefaria.helper.texts",
        "api",
        "powered_by",
        "webhooks",
        "sso",
        "social",
    ]
)
