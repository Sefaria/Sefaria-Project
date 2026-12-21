"""Django settings for the Playwright e2e job's site on a GitHub runner (build/ci/start-e2e-app.sh).

start-e2e-app.sh copies this file to sefaria/local_settings.py. It starts from the example settings
and overrides what the runner needs: https://www.sefaria.test and https://voices.sefaria.test behind
nginx, SQLite and Redis on the runner, and the node server for server-side rendering, as in
production.

Read from the environment (start-e2e-app.sh exports them):
  E2E_WORK         the job's work directory: SQLite database and collected static files
  E2E_SECRET_KEY   per-run random key, shared by every process of the run (migrate, gunicorn)
"""

import os

from sefaria.local_settings_example import *  # noqa: F403

WORK = os.environ["E2E_WORK"]

DEBUG = False
SECRET_KEY = os.environ["E2E_SECRET_KEY"]
DATABASES = {
    **DATABASES,  # noqa: F405
    "default": {**DATABASES["default"], "NAME": os.path.join(WORK, "db.sqlite")},  # noqa: F405
}
STATIC_ROOT = os.path.join(WORK, "static-collected")

# The site's hosts. Three labels (www.<domain>) so the tests derive the shared cookie domain
# .sefaria.test the same way they derive .sefaria.org.
DOMAIN_MODULES = {
    "en": {"library": "https://www.sefaria.test", "voices": "https://voices.sefaria.test"},
    "he": {"library": "https://www.sefaria.test", "voices": "https://voices.sefaria.test"},
}
ALLOWED_HOSTS = [".sefaria.test", "localhost", "127.0.0.1"]
CSRF_TRUSTED_ORIGINS = ["https://*.sefaria.test"]
SESSION_COOKIE_DOMAIN = ".sefaria.test"
FRONT_END_URL = "https://www.sefaria.test"

# Server-side rendering by the node server, as in production. Fail instead of silently falling
# back to browser rendering, so a broken SSR shows up as failing pages, not as flaky tests.
USE_NODE = True
NODE_HOST = "http://127.0.0.1:3000"
FAIL_IF_NODE_SSR_UNAVAILABLE = True

# Pinned so a runner's geo-IP never flips the site to the Hebrew domain mid-test.
PINNED_IPCOUNTRY = "US"

# Redis caches, as in production. The example settings use a dummy cache, which makes every page
# rebuild the whole table of contents from Mongo (about 16 s a request).
CACHES = {
    "shared": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/1",
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            "SERIALIZER": "sefaria.system.serializers.JSONSerializer",
        },
        "TIMEOUT": None,
    },
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/0",
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
        "TIMEOUT": 60 * 60 * 24 * 30,
    },
}

# Google's reCAPTCHA test keys (from the example settings) fail a system check when DEBUG is off.
SILENCED_SYSTEM_CHECKS = ["django_recaptcha.recaptcha_test_key_error"]

# Community books: uploaded originals go to the work directory, not GCS, and Celery stays off so
# the listing refresh runs inline. The ids are the Playwright accounts that
# build/ci/start-e2e-app.sh creates (PLAYWRIGHT_USER, then PLAYWRIGHT_SUPERUSER); the regular user
# is exempt from the daily upload cap so a run of upload specs is not stopped by it.
COMMUNITY_BOOKS_STORAGE = "local"
COMMUNITY_BOOKS_LOCAL_ROOT = os.path.join(WORK, "community-books")
COMMUNITY_BOOK_RATE_LIMIT_EXEMPT_IDS = [900000001]
CELERY_ENABLED = False
