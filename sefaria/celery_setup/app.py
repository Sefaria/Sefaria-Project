import structlog
from celery import Celery

from sefaria.celery_setup.config import generate_config_from_env

logger = structlog.get_logger(__name__)

app = Celery("sefaria")
raw_config, redis_config, sentinel_config = generate_config_from_env()
app.conf.update(**raw_config, result_expires=1800)
# A worker knows only the tasks of these packages: a task whose package is missing here is sent
# by the web process and then refused by the worker as unregistered.
TASK_PACKAGES = [
    "sefaria.helper.llm",
    "sefaria.helper.linker",
    "sefaria.helper.crm",
    "sefaria.helper.texts",
    "sefaria.community_books",
    "api",
    "webhooks",
]
app.autodiscover_tasks(packages=TASK_PACKAGES)
