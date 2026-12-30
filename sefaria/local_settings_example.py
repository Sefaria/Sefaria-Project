# An example of settings needed in a local_settings.py file.
# copy this file to sefaria/local_settings.py and provide local info to run.
import json
import os
import sys
from datetime import timedelta

import structlog

import sefaria.system.logging as sefaria_logging

# These are things you need to change!

################
# YOU ONLY NEED TO CHANGE "NAME" TO THE PATH OF YOUR SQLITE DATA FILE
# If the db.sqlite file does not exist, simply list a path where it can be created.
# You can set the path to /path/to/Sefaria-Project/db.sqlite, since we git-ignore all sqlite files
# (you do not need to create the empty db.sqlite file, as Django will handle that later)
# ########################################
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",  # Add 'postgresql_psycopg2', 'mysql', 'sqlite3' or 'oracle'.
        "NAME": "/path/to/Sefaria-Project/db.sqlite",  # Path to where you would like the database to be created including a file name, or path to an existing database file if using sqlite3.
        "USER": "",  # Not used with sqlite3.
        "PASSWORD": "",  # Not used with sqlite3.
        "HOST": "",  # Set to empty string for localhost. Not used with sqlite3.
        "PORT": "",  # Set to empty string for default. Not used with sqlite3.
    },
    "vector_db": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "pgvector",
        "USER": "",
        "PASSWORD": "",
        "HOST": "localhost",
        "PORT": "5432",
    },
}

"""
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': 'name of db table here',
        'USER': 'name of db user here',
        'PASSWORD': 'password here',
        'HOST': '127.0.0.1',
        'PORT': '',
    }
}"""


################ User-defined Settings ###########################################################################
# SILENCED_SYSTEM_CHECKS = ['captcha.recaptcha_test_key_error']

DOMAIN_MODULES = {
    "en": {
        "library": "http://localhost:8000",
        "voices": "http://voices.localhost:8000",
    },
    "he": {
        "library": "http://localhost:8000",
        "voices": "http://voices.localhost:8000",
    },
}
ALLOWED_HOSTS = ["127.0.0.1", "0.0.0.0", "[::1]", "localhost", "voices.localhost"]
CSRF_TRUSTED_ORIGINS = ["https://*.sefaria.org"]

ADMINS = ("you@example.com",)
ADMIN_PATH = "somethingsomething"  # This will be the path to the admin site, locally it can also be 'admin'

PINNED_IPCOUNTRY = "IL"  # Sets request.country_code when no cf-ipcountry header is present; drives parashat hashavua diaspora/Israel schedule and location-targeted Strapi banners/modals.

MONGO_REPLICASET_NAME = None  # If the below is a list, this should be set to something other than None.
# This can be either a string of one mongo host server or a list of `host:port` string pairs. So either e.g "localhost" of ["localhost:27017","localhost2:27017" ]
MONGO_HOST = "localhost"
MONGO_PORT = 27017  # Not used if the above is a list
# Name of the MongoDB database to use.
SEFARIA_DB = "sefaria"  # Change if you named your db something else
SEFARIA_DB_USER = ""  # Leave user and password blank if not using Mongo Auth
SEFARIA_DB_PASSWORD = ""
APSCHEDULER_NAME = "apscheduler"


""" These are some examples of possible caches. more here: https://docs.djangoproject.com/en/1.11/topics/cache/"""
CACHES = {
    "shared": {
        "BACKEND": "django.core.cache.backends.dummy.DummyCache",
    },
    "default": {
        "BACKEND": "django.core.cache.backends.dummy.DummyCache",
    },
}
"""
CACHES = {
    'shared': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': '/home/ephraim/www/sefaria/django_cache/',
    },
    'default': {
        'BACKEND': 'django.core.cache.backends.filebased.FileBasedCache',
        'LOCATION': '/home/ephraim/www/sefaria/django_cache/',
    }
}
"""

SESSION_CACHE_ALIAS = "default"
USER_AGENTS_CACHE = "default"
SHARED_DATA_CACHE_ALIAS = "shared"

"""THIS CACHE DEFINITION IS FOR USE WITH NODE AND SERVER SIDE RENDERING"""
"""
CACHES = {
    "shared": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/1", #The URI used to look like this "127.0.0.1:6379:0"
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            #"SERIALIZER": "django_redis.serializers.json.JSONSerializer", #this is the default, we override it to ensure_ascii=False
            "SERIALIZER": "sefaria.system.serializers.JSONSerializer",
        },
        "TIMEOUT": None,
    },
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": "redis://127.0.0.1:6379/0", #The URI used to look like this "127.0.0.1:6379:0"
        "OPTIONS": {
            "CLIENT_CLASS": "django_redis.client.DefaultClient",
            #"PASSWORD": "secretpassword", # Optional
        },
        "TIMEOUT": 60 * 60 * 24 * 30,
    },
}
"""

"""THIS CACHE DEFINITION POINTS AT REDIS SENTINEL. Only useful if SENTINEL_HEADLESS_URL below is set;
local dev has no Sentinel, so most developers want the example above."""
"""
from sefaria.system.redis_sentinel import RedisConfig, SentinelConfig, get_django_redis_cache_options

_redis_config = RedisConfig(REDIS_URL, REDIS_PASSWORD, REDIS_PORT)
_sentinel_config = SentinelConfig(SENTINEL_HEADLESS_URL, SENTINEL_PASSWORD, REDIS_PORT, SENTINEL_TRANSPORT_OPTS, SENTINEL_MASTER_SET)
_shared_location, _shared_options = get_django_redis_cache_options(_redis_config, _sentinel_config, SHARED_CACHE_DB_NUM, read_from_replicas=False)
_shared_options["SERIALIZER"] = "sefaria.system.serializers.JSONSerializer"
_default_location, _default_options = get_django_redis_cache_options(_redis_config, _sentinel_config, DEFAULT_CACHE_DB_NUM)

CACHES = {
    "shared": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": _shared_location,
        "OPTIONS": _shared_options,
        "TIMEOUT": None,
        "KEY_PREFIX": DEPLOY_ENV,
    },
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": _default_location,
        "OPTIONS": _default_options,
        "TIMEOUT": 60 * 60 * 24 * 30,
        "KEY_PREFIX": DEPLOY_ENV,
    },
}
"""

SITE_PACKAGE = "sites.sefaria"


################ Default Settings (Don't change these unless you know what you are doing) ###############################
DEBUG = True
OFFLINE = False
DOWN_FOR_MAINTENANCE = False
MAINTENANCE_MESSAGE = ""

# Location of Strapi CMS instance
# For local development, Strapi is located at http://localhost:1337 by default
STRAPI_LOCATION = None
STRAPI_PORT = None

# ActiveCampaign API credentials for newsletter sign-up.
# Get your token from ActiveCampaign → Settings → Developer.
# Set to None to disable newsletter functionality; the sign-up page will show
# a "not available" message instead of the form.
ACTIVECAMPAIGN_API_TOKEN = None
ACTIVECAMPAIGN_ACCOUNT_NAME = None


MANAGERS = ADMINS

SECRET_KEY = "insert your long random secret key here !"
# Read from the environment so no real secret lives in this file; unset disables chatbot user tokens.
CHATBOT_USER_ID_SECRET = os.getenv("CHATBOT_USER_ID_SECRET")
# Secret shared with the AI chatbot for MCP sign-in, and the chatbot callback URLs it may
# redirect to (e.g. ["http://localhost:8001/oauth/sefaria/callback"]). None disables MCP sign-in.
MCP_TOKEN_SECRET = None
MCP_AUTH_CALLBACK_URLS = []


EMAIL_HOST = "localhost"
EMAIL_PORT = 1025
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"

# Example using anymail, replaces block above
# EMAIL_BACKEND = 'anymail.backends.mandrill.EmailBackend'
# DEFAULT_FROM_EMAIL = "Sefaria <hello@sefaria.org>"
# ANYMAIL = {
#    "MANDRILL_API_KEY": "your api key",
# }


# ElasticSearch server
# URL to connect to ES server.
# Set this to https://sefaria.org:443/api/search to connect to production search.
# If ElasticSearch server has a password use the following format: http(s)://{username}:{password}@{base_url}
SEARCH_URL = "http://localhost:9200"

SHOW_UNRELEASED_CONTENT = (
    False  # Only the staff site (preprod) sets True. When False, records marked unreleased are invisible.
)
SEARCH_INDEX_ON_SAVE = False  # Whether to send texts and source sheet to Search Host for indexing after save
SEARCH_INDEX_NAME_TEXT = "text"  # name of the ElasticSearch index to use
SEARCH_INDEX_NAME_SHEET = "sheet"
SEARCH_INDEX_NAME_TOPIC = "topic"  # topics and authors (authors are a subtype of topic) - powers /api/entity-search
SEARCH_INDEX_NAME_BOOK = "book"  # Index (book) records - powers /api/entity-search
SEARCH_INDEX_NAME_CATEGORY = "category"  # searchable TOC categories - powers category results on the Books tab

# Node Server
USE_NODE = False
NODE_HOST = "http://localhost:4040"
NODE_TIMEOUT = 10
FAIL_IF_NODE_SSR_UNAVAILABLE = False  # set to True for debugging purposes only if USE_NODE

SEFARIA_DATA_PATH = "/path/to/your/Sefaria-Data"  # used for Data
SEFARIA_EXPORT_PATH = "/path/to/your/Sefaria-Data/export"  # used for exporting texts


GOOGLE_GTAG = "your gtag id here"
GOOGLE_TAG_MANAGER_CODE = "you tag manager code here"

HOTJAR_ID = None

# Determine which CRM connection implementations to use
CRM_TYPE = "NONE"  # "SALESFORCE" || "NATIONBUILDER" || "NONE"

# Integration with a NationBuilder list
NATIONBUILDER_SLUG = ""
NATIONBUILDER_TOKEN = ""
NATIONBUILDER_CLIENT_ID = ""
NATIONBUILDER_CLIENT_SECRET = ""

# Integration with Salesforce
SALESFORCE_BASE_URL = ""
SALESFORCE_CLIENT_ID = ""
SALESFORCE_CLIENT_SECRET = ""

# Issue bans to Varnish on update.
USE_VARNISH = False
FRONT_END_URL = "http://localhost:8000"  # This one wants the http://
VARNISH_ADM_ADDR = "localhost:6082"  # And this one doesn't
VARNISH_HOST = "localhost"
VARNISH_FRNT_PORT = 8040
VARNISH_SECRET = "/etc/varnish/secret"
# Use ESI for user box in header.
USE_VARNISH_ESI = False

# Prevent modification of Index records
DISABLE_INDEX_SAVE = False

# When True this process neither builds nor serves autocompleters: startup skips the
# expensive build (which otherwise reruns on every server reload) and the completion
# endpoints fail fast.  Completion traffic belongs to the name service when deployed.
DISABLE_AUTOCOMPLETER = False

# When True this process is a standalone name (autocomplete) service: every host serves
# only the completion endpoints in sefaria/urls_name.py.  Deployed alongside web servers
# that run with DISABLE_AUTOCOMPLETER = True.
NAME_SERVICE = False

# Turns on loading of machine learning models to run linker
ENABLE_LINKER = False

# Caching with Cloudflare
CLOUDFLARE_ZONE = ""
CLOUDFLARE_EMAIL = ""
CLOUDFLARE_TOKEN = ""

# OAUTH these fields dont need to be filled in. they are only required for oauth2client to __init__ successfully
GOOGLE_OAUTH2_CLIENT_ID = ""
GOOGLE_OAUTH2_CLIENT_SECRET = ""
# This is the field that is actually used
GOOGLE_OAUTH2_CLIENT_SECRET_FILEPATH = ""

GOOGLE_APPLICATION_CREDENTIALS_FILEPATH = ""

GEOIP_DATABASE = "data/geoip/GeoLiteCity.dat"
GEOIPV6_DATABASE = "data/geoip/GeoLiteCityv6.dat"
GPU_SERVER_URL = "http://localhost:5000"

# SSO (Google + Apple Sign In via django-allauth)
GOOGLE_SSO_CLIENT_ID = ""
APPLE_SSO_CLIENT_ID = "org.sefaria.web.signin"
APPLE_SSO_IOS_BUNDLE_ID = "org.sefaria.sefariaApp"
APPLE_SSO_TEAM_ID = ""
APPLE_SSO_KEY_ID = ""
APPLE_SSO_PRIVATE_KEY = ""

# Sefaria Social identity token (social/token.py: POST /api/social/token, GET /.well-known/sefaria-social-jwks.json).
# RSA private keys only Django holds, as a list of {"kid": ..., "pem": ...}. The FIRST key signs
# (RS256); every key is published in the JWKS. Empty: the token endpoint answers 503 and the JWKS
# is empty. Django never generates a key itself. Make one with:
#   openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 -out social-token-2026-11.pem
# and set kid to something that names it, e.g. "2026-11". In the Helm configmap the list is read
# from the SOCIAL_TOKEN_PRIVATE_KEYS env var as JSON (newlines in the PEM escaped as \n).
# Rotation: (1) append the new key (published, not yet signing) and wait for JWKS caches to expire
# (Cache-Control max-age 300s, plus whatever the verifiers cache); (2) move it first, so it signs;
# (3) after the old key's last tokens expire (SOCIAL_TOKEN_LIFETIME_SECONDS) and caches turn over,
# remove the old key.
# The Wiki for Torah's token (wiki/views.py: POST /api/wiki/token) uses these same three settings.
SOCIAL_TOKEN_PRIVATE_KEYS = []
# The token's `iss`. Empty: the English library origin from DOMAIN_MODULES (the same on every domain).
SOCIAL_TOKEN_ISSUER = ""
SOCIAL_TOKEN_LIFETIME_SECONDS = 600

# Account deletion webhook (social/user_deleted.py): after delete_user_account succeeds, a
# Celery task POSTs a signed {"event": "user.deleted", ...} to each URL. Empty list: nothing is sent.
# The secret is shared with each receiver (HMAC-SHA256, header X-Sefaria-Signature: sha256=<hex>);
# make one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
USER_DELETED_WEBHOOK_URLS = []
USER_DELETED_WEBHOOK_SECRET = None

# Signs Sefaria Social's calls to /api/social/internal/* (social/signing.py), the same scheme as
# the webhook above; shared with Social's SEFARIA_INTERNAL_SECRET. Used by room invitations by
# email (social/room_invites.py). None: those endpoints answer 503 and Social says inviting by
# email is unavailable.
SOCIAL_INTERNAL_SECRET = None

# Simple JWT
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=90),
    "ROTATE_REFRESH_TOKENS": True,
    "SIGNING_KEY": "a signing key: at least 256 bits",
}

# Celery - the following section defines variables to connect to the celery broker. This can be either redis or redis sentinel
# Either define SENTINEL_HEADLESS_URL if using sentinel or REDIS_URL for a simple redis instance
# If using sentinel, also pass any variables prefixed with SENTINEL. Otherwise, they can be left as default.
# All other variables need to be defined if connecting to either redis or redis sentinel
REDIS_URL = "redis://127.0.0.1"
REDIS_PORT = 6379  # the port exposed on either redis or redis sentinel. default for sentinel is 26379
REDIS_PASSWORD = None
SENTINEL_HEADLESS_URL = None
SENTINEL_PASSWORD = None
SENTINEL_TRANSPORT_OPTS = {}
CELERY_REDIS_BROKER_DB_NUM = 2
CELERY_REDIS_RESULT_BACKEND_DB_NUM = 3
CELERY_QUEUES = {}
CELERY_ENABLED = False
# END Celery

# CACHES and GenCache share Celery's Redis; keep these DB numbers distinct from CELERY_REDIS_*_DB_NUM.
SENTINEL_MASTER_SET = "mymaster"  # the Bitnami redis chart's default sentinel.masterSet
DEFAULT_CACHE_DB_NUM = 4
SHARED_CACHE_DB_NUM = 5
GENCACHE_REDIS_DB_NUM = 6
# How often each process re-checks a GenCache counter, i.e. how stale a peer's copy can get,
# and the most a process waits before rebuilding after Redis loses its keyspace.
GENCACHE_CHECK_INTERVAL_SECONDS = 2
GENCACHE_JITTER_MAX_SECONDS = 3

# Prefixes CACHES and GenCache keys, so deployments sharing one Redis (e.g. cauldrons) don't
# collide. Empty means no prefix.
DEPLOY_ENV = ""

# Slack
SLACK_URL = ""

# Key which identifies the Sefaria app as opposed to a user
# using our API outside of the app. Mainly for registration
MOBILE_APP_KEY = "MOBILE_APP_KEY"

# Donor-status webhooks (webhooks/). Each is None by default, which turns that part off
# without breaking anything: the endpoint answers 503 "<source>_webhook_not_configured" (so
# the sender keeps retrying until it is set) and the warning log names the missing setting.
#
# The `whsec_...` signing secret GoFundMe Pro generates for our endpoint (Webhooks → Endpoints).
CLASSY_WEBHOOK_SECRET = None
# A shared secret WE choose (at least 32 random bytes, e.g.
# `python -c "import secrets; print(secrets.token_urlsafe(32))"`), stored in the Salesforce
# Named Credential and sent in the X-Sefaria-Webhook-Secret header.
SALESFORCE_WEBHOOK_SECRET = None
# OAuth client credentials from GoFundMe Pro's developer settings, used to look up a donor's
# email address when the webhook payload lacks it. None → those donors are logged as
# unresolved ("classy_api_not_configured") and skipped.
CLASSY_API_CLIENT_ID = None
CLASSY_API_CLIENT_SECRET = None

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json_formatter": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
        },
    },
    "handlers": {
        "default": {
            "class": "logging.StreamHandler",
            "formatter": "json_formatter",
        },
    },
    "loggers": {
        "": {
            "handlers": ["default"],
            "propagate": False,
        },
        "django": {
            "handlers": ["default"],
            "propagate": False,
        },
        "django.request": {
            "handlers": ["default"],
            "propagate": False,
        },
    },
}

structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_logger_name,
        sefaria_logging.add_severity,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        sefaria_logging.log_exception_info,
        structlog.processors.UnicodeDecoder(),
        sefaria_logging.decompose_request_info,
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    context_class=structlog.threadlocal.wrap_dict(dict),
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

SENTRY_DSN = None
CLIENT_SENTRY_DSN = None

# Fail gracefully when decorator conditional_graceful_exception on function. This should be set to True on production
# Example: If a text or ref cannot be properly loaded, fail gracefully and let the server continue to run
FAIL_GRACEFULLY = False
if "pytest" in sys.modules:
    FAIL_GRACEFULLY = False

WEBHOOK_USERNAME = os.getenv("WEBHOOK_USERNAME")
WEBHOOK_PASSWORD = os.getenv("WEBHOOK_PASSWORD")

POWERED_BY_FORMSTACK_HMAC_SECRET = os.getenv("POWERED_BY_FORMSTACK_HMAC_SECRET")

SESSION_SAVE_EVERY_REQUEST = True
SESSION_SERIALIZER = (
    "django.contrib.sessions.serializers.JSONSerializer"  # this is the default anyway right now, but make sure
)

# Session cookie settings for cross-subdomain support
# Set this to your top-level domain (e.g., '.example.com') to allow session cookies
# to work across all subdomains. The leading dot is important!
SESSION_COOKIE_DOMAIN = ".example.com"  # Change this to your actual domain
SESSION_COOKIE_SECURE = True  # Set to True if using HTTPS
SESSION_COOKIE_HTTPONLY = True  # Recommended for security
SESSION_COOKIE_SAMESITE = "Lax"  # Modern browsers require this

CSRF_COOKIE_SECURE = True  # Set to True if using HTTPS
CSRF_COOKIE_HTTPONLY = False  # Must be False for CSRF tokens to work with JavaScript
CSRF_COOKIE_SAMESITE = "Lax"  # Modern browsers require this

CHATBOT_API_BASE_URL = os.getenv("CHATBOT_API_BASE_URL", "https://chat-dev.sefaria.org/api")
# Use the local Vite dev server script instead of the hosted UMD bundle.
CHATBOT_USE_LOCAL_SCRIPT = True
# Where the ai-chatbot repo (the <lc-chatbot> Library Assistant widget) is checked out on this machine.
# A relative path is resolved from the Sefaria-Project folder. Django does not read this today; the
# Playwright e2e tests read the same-named environment variable (see e2e-tests/example.env) to load the
# assistant's translation files from <AI_CHATBOT_REPO_PATH>/src/i18n/locales/{en,he}.json.
AI_CHATBOT_REPO_PATH = os.getenv("AI_CHATBOT_REPO_PATH", "../ai-chatbot")

GEMINI_API_KEY = ""  # API key for Gemini embedding model (used by semantic search)
SEMANTIC_SEARCH_API_TOKEN = ""  # Bearer token for the /api/knn-search endpoint
SEMANTIC_SEARCH_TABLE_VERSION = os.getenv(
    "SEMANTIC_SEARCH_TABLE_VERSION", "new"
)  # "legacy" uses library_chunks; "new" uses chunk_metadata + vectors
