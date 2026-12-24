"""Django settings for the Playwright e2e job's site on a GitHub runner (build/ci/start-e2e-app.sh).

start-e2e-app.sh copies this file to sefaria/local_settings.py. It starts from the example settings
and overrides what the runner needs: https://www.sefaria.test and https://voices.sefaria.test behind
nginx, SQLite and Redis on the runner, and the node server for server-side rendering, as in
production.

Read from the environment (start-e2e-app.sh exports them):
  E2E_WORK         the job's work directory: SQLite database and collected static files
  E2E_SECRET_KEY   per-run random key, shared by every process of the run (migrate, gunicorn)
  E2E_CHATBOT_USER_ID_SECRET  per-run random key that signs the Library Assistant user token
  E2E_AUTOCOMPLETE '0' leaves search autocomplete out, for suites that never use it: building its tables
                   is most of the site's startup time. On unless set.
  E2E_BDD_SITE     '1' for the behavior specs (.github/workflows/bdd-specs.yaml): what production has and
                   their stories mention, but the @pr tests were not written for. See the end of the file.
"""

import os

from sefaria.local_settings_example import *  # noqa: F403

WORK = os.environ["E2E_WORK"]

DEBUG = False
SECRET_KEY = os.environ["E2E_SECRET_KEY"]
# Pages give a signed-in user with the Library Assistant on a token for the assistant's server, and only when
# this is set (the example settings leave it unset). The settings stories answer that server with a fake
# (e2e-tests/support/assistantSettingsFake.ts), so the key only has to exist.
CHATBOT_USER_ID_SECRET = os.environ["E2E_CHATBOT_USER_ID_SECRET"]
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

DISABLE_AUTOCOMPLETER = os.environ.get("E2E_AUTOCOMPLETE", "1") == "0"

if os.environ.get("E2E_BDD_SITE") == "1":
    # Hebrew on its own domain, as in production.
    DOMAIN_MODULES["he"] = {"library": "https://www.sefaria-il.test", "voices": "https://chiburim.sefaria-il.test"}
    ALLOWED_HOSTS += [".sefaria-il.test"]
    CSRF_TRUSTED_ORIGINS += ["https://*.sefaria-il.test"]
    # The Google button shows only with a client id. Pressing it can't sign in.
    GOOGLE_SSO_CLIENT_ID = "e2e-no-such-client"
    # Google's public test keys, so stories can sign up: the captcha shows, and accepts everyone.
    # https://developers.google.com/recaptcha/docs/faq
    RECAPTCHA_PUBLIC_KEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"
    RECAPTCHA_PRIVATE_KEY = "6LeIxAcTAAAAAGG-vFI1TnRWxMZNFuojJ4WifJWe"
    # Pages ask for banners and modals only when Strapi is set. The stories answer that request themselves;
    # nothing listens here, so any other request fails at once and the page shows none.
    STRAPI_LOCATION = "http://127.0.0.1"
    STRAPI_PORT = 9
