# Django settings for sefaria project.

import os.path

from django.utils.translation import gettext_lazy as _


def relative_to_abs_path(*x):
    return os.path.join(os.path.dirname(os.path.realpath(__file__)), *x)


# Local time zone for this installation. Choices can be found here:
# http://en.wikipedia.org/wiki/List_of_tz_zones_by_name
# although not all choices may be available on all operating systems.
# On Unix systems, a value of None will cause Django to use the same
# timezone as the operating system.
# If running in a Windows environment this must be set to the same as your
# system time zone.
TIME_ZONE = "America/Halifax"

# Language code for this installation. All choices can be found here:
# http://www.i18nguy.com/unicode/language-identifiers.html
LANGUAGE_CODE = "en"

LANGUAGES = (
    ("en", _("English")),
    ("he", _("Hebrew")),
)

SITE_ID = 1

# If you set this to False, Django will make some optimizations so as not
# hereto load the internationalization machinery.
USE_I18N = True

# If you set this to False, Django will not format dates, numbers and
# calendars according to the current locale.

# If you set this to False, Django will not use timezone-aware datetimes.
USE_TZ = True

# Django 3.2+: preserve existing integer PKs on legacy Django apps.
# Avoids auto-generating BigAutoField migrations against existing tables.
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"

# Absolute filesystem path to the directory that will hold user-uploaded files.
# Example: "/home/media/media.lawrence.com/media/"
MEDIA_ROOT = ""

# URL that handles the media served from MEDIA_ROOT. Make sure to use a
# trailing slash.
# Examples: "http://media.lawrence.com/media/", "http://example.com/media/"
MEDIA_URL = ""

# Absolute path to the directory static files should be collected to.
# Don't put anything in this directory yourself; store your static files
# in apps' "static/" subdirectories and in STATICFILES_DIRS.
# Example: "/home/media/media.lawrence.com/static/"
STATIC_ROOT = "/app/static-collected"


# URL prefix for static files.
# Example: "http://media.lawrence.com/static/"
def get_static_url():
    if os.getenv("FRONT_END_URL"):
        return os.getenv("FRONT_END_URL").replace("http://", "https://") + "/static/"
    return "/static/"


STATIC_URL = get_static_url()


# List of finder classes that know how to find static files in
# various locations.
STATICFILES_FINDERS = (
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
    #'django.contrib.staticfiles.finders.DefaultStorageFinder',
)

STATICFILES_DIRS = [
    relative_to_abs_path("../static/"),
    # Sefaria design system tokens (Sefaria/design-system), installed by npm and served as
    # static/design-system/core.css and semantic.css. Pinned in package.json.
    ("design-system", relative_to_abs_path("../node_modules/@sefaria/design-system")),
]

# Hosts where ?design_system=<branch or commit> previews an unreleased design-system version
# (sefaria/utils/design_system.py). Never production. Entries starting with "." match subdomains.
DESIGN_SYSTEM_PREVIEW_HOSTS = [
    "localhost",
    "127.0.0.1",
    ".cauldron.sefaria.org",
    "sefariastaging.org",
    ".sefariastaging.org",
    "sefariastaging-il.org",
    ".sefariastaging-il.org",
]

# Make this unique, and don't share it with anybody.
SECRET_KEY = ""
CHATBOT_USER_ID_SECRET = None  # Must be set in local_settings / env; 'secret' is rejected outside DEBUG
SESSION_ID_AUTH_HEADER = "HTTP_X_SESSION_ID"
# Secret shared with the AI chatbot for MCP sign-in (see api/mcp_auth_views.py and
# SessionIDAuthMiddleware). Unset disables MCP sign-in and MCP token access. Read from the
# environment here so a deployment's env secret enables it even when its local_settings doesn't
# define it.
MCP_TOKEN_SECRET = os.getenv("MCP_TOKEN_SECRET") or None
# Where /api/mcp/authorize may send a sign-in result: the chatbot's OAuth callback URLs,
# comma-separated, matched exactly.
MCP_AUTH_CALLBACK_URLS = [url.strip() for url in os.getenv("MCP_AUTH_CALLBACK_URLS", "").split(",") if url.strip()]
CHATBOT_USE_LOCAL_SCRIPT = False

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [
            relative_to_abs_path("../templates/"),
        ],
        "OPTIONS": {
            "context_processors": [
                # Insert your TEMPLATE_CONTEXT_PROCESSORS here or use this
                # list if you haven't customized them:
                "django.contrib.auth.context_processors.auth",
                "django.template.context_processors.debug",
                "django.template.context_processors.i18n",
                "django.template.context_processors.media",
                "django.template.context_processors.static",
                "django.template.context_processors.tz",
                "django.contrib.messages.context_processors.messages",
                "django.template.context_processors.request",
                "sefaria.system.context_processors.global_settings",
                "sefaria.system.context_processors.cache_timestamp",
                "sefaria.system.context_processors.large_data",
                "sefaria.system.context_processors.body_flags",
                "sefaria.system.context_processors.chatbot_user_token",
                "sefaria.system.context_processors.design_system",
                "sefaria.system.context_processors.base_props",
                "sefaria.system.context_processors.module_context",
            ],
            "loaders": [
                "django.template.loaders.filesystem.Loader",
                "django.template.loaders.app_directories.Loader",
            ],
        },
    },
]

MIDDLEWARE = [
    "django_hosts.middleware.HostsRequestMiddleware",  # must be first
    "sefaria.system.middleware.ApiCorsPreflightMiddleware",
    "sefaria.system.middleware.SessionCookieDomainMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "sefaria.system.middleware.SessionIDAuthMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django_user_agents.middleware.UserAgentMiddleware",
    "sefaria.system.middleware.ModuleMiddleware",
    "sefaria.system.middleware.LocationSettingsMiddleware",
    "sefaria.system.middleware.WebSessionRedirectMiddleware",
    "sefaria.system.middleware.LanguageCookieMiddleware",
    "sefaria.system.middleware.LanguageSettingsMiddleware",
    "sefaria.system.middleware.ProfileMiddleware",
    "sefaria.helper.reader_choice.ReaderChoiceMiddleware",
    "sefaria.system.middleware.CORSDebugMiddleware",
    "sefaria.system.middleware.SharedCacheMiddleware",
    "django_structlog.middlewares.RequestMiddleware",
    *(["sefaria.system.middleware.MaxRSSMiddleware"] if os.environ.get("ENABLE_MAXRSS_MIDDLEWARE") else []),
    #'easy_timezones.middleware.EasyTimezoneMiddleware',
    #'django.middleware.cache.UpdateCacheMiddleware',
    #'django.middleware.cache.FetchFromCacheMiddleware',
    "allauth.account.middleware.AccountMiddleware",
    "sefaria.system.middleware.ClearSsoNextCookieMiddleware",
    "django_hosts.middleware.HostsResponseMiddleware",  # must be last
]

ROOT_URLCONF = "sefaria.urls"

# Python dotted path to the WSGI application used by Django's runserver.
WSGI_APPLICATION = "sefaria.wsgi.application"

INSTALLED_APPS = (
    "adminsortable",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.sites",
    "django.contrib.messages",
    "reader",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "emailusernames",
    "guides",
    "sefaria.gauth",
    "django_topics.apps.DjangoTopicsAppConfig",
    "powered_by.apps.PoweredByAppConfig",
    "dedications.apps.DedicationsAppConfig",
    "django_recaptcha",
    "django.contrib.admin",
    "anymail",
    "webpack_loader",
    "django_user_agents",
    "rest_framework",
    "remote_config.apps.RemoteConfigConfig",
    #'easy_timezones'
    # Uncomment the next line to enable admin documentation:
    # 'django.contrib.admindocs',
    "django_hosts",
    "pgvector.django",
    "semantic_search",
    "django.contrib.postgres",
    "sso.apps.SsoConfig",
    "social.apps.SocialConfig",
    "webhooks",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.socialaccount.providers.apple",
    "allauth.headless",
)

DATABASE_ROUTERS = ["semantic_search.router.SemanticSearchRouter"]

SEMANTIC_SEARCH_API_TOKEN = os.environ.get("SEMANTIC_SEARCH_API_TOKEN", "")
SEMANTIC_SEARCH_TABLE_VERSION = os.environ.get("SEMANTIC_SEARCH_TABLE_VERSION", "new")

# Deployed app version (semantic-release tag), set as a pod env var by the Helm chart.
# Empty in local dev, where no deploy has happened.
APP_VERSION = os.environ.get("APP_VERSION", "")

# TLS terminates at the ingress/load balancer; without this, request.is_secure()
# (and anything built from request.build_absolute_uri(), e.g. allauth's OAuth2
# callback URLs) incorrectly reports 'http' behind the proxy.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

LOGIN_URL = "login"

LOGIN_REDIRECT_URL = "home"

LOGOUT_REDIRECT_URL = "home"

AUTHENTICATION_BACKENDS = (
    "emailusernames.backends.EmailAuthBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    )
}

SESSION_SAVE_EVERY_REQUEST = True
SESSION_SERIALIZER = (
    "django.contrib.sessions.serializers.JSONSerializer"  # this is the default anyway right now, but make sure
)

LOCALE_PATHS = (relative_to_abs_path("../locale"),)

# A sample logging configuration. The only tangible logging
# performed by this configuration is to send an email to
# the site admins on every HTTP 500 error when DEBUG=False.
# See http://docs.djangoproject.com/en/dev/topics/logging for
# more details on how to customize your logging configuration.

""" to use logging, in any module:
# import the logging library
import structlog

# Get an instance of a logger
logger = structlog.get_logger(__name__)

#log stuff
logger.critical()
logger.error()
logger.warning()
logger.info()
logger.debug()
"""

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s - %(levelname)s %(name)s: %(message)s"},
        "simple": {"format": "%(levelname)s %(message)s"},
        "verbose": {"format": "%(asctime)s - %(levelname)s: [%(name)s] %(process)d %(thread)d %(message)s"},
    },
    "filters": {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
        "require_debug_true": {"()": "sefaria.utils.log.RequireDebugTrue"},
        "exclude_errors": {
            "()": "sefaria.utils.log.ErrorTypeFilter",
            "error_types": ["BookNameError"],
            "exclude": True,
        },
        "filter_book_name_errors": {
            "()": "sefaria.utils.log.ErrorTypeFilter",
            "error_types": ["BookNameError", "InputError"],
            "exclude": False,
        },
    },
    "handlers": {
        "default": {
            "level": "WARNING",
            "filters": ["exclude_errors"],
            "class": "logging.handlers.RotatingFileHandler",
            "filename": relative_to_abs_path("../log/sefaria.log"),
            "maxBytes": 1024 * 1024 * 5,  # 5 MB
            "backupCount": 20,
            "formatter": "verbose",
        },
        "book_name_errors": {
            "level": "ERROR",
            "filters": ["filter_book_name_errors"],
            "class": "logging.handlers.RotatingFileHandler",
            "filename": relative_to_abs_path("../log/sefaria_book_errors.log"),
            "maxBytes": 1024 * 1024 * 5,  # 5 MB
            "backupCount": 20,
            "formatter": "verbose",
        },
        "null": {
            "level": "INFO",
            "class": "logging.NullHandler",
        },
        "mail_admins": {
            "level": "ERROR",
            "filters": ["require_debug_false"],
            "class": "django.utils.log.AdminEmailHandler",
        },
        "request_handler": {
            "level": "WARNING",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": relative_to_abs_path("../log/django_request.log"),
            "maxBytes": 1024 * 1024 * 5,  # 5 MB
            "backupCount": 20,
            "formatter": "standard",
        },
    },
    "loggers": {
        "": {"handlers": ["default", "book_name_errors"], "level": "INFO", "propagate": True},
        "django": {
            "handlers": ["null"],
            "propagate": False,
            "level": "INFO",
        },
        "django.request": {
            "handlers": ["mail_admins", "request_handler"],
            "level": "INFO",
            "propagate": True,
        },
    },
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": "/var/tmp/django_cache",
    }
}


# The developer tab in settings and its routes (/api/developer/*, the email confirmation link).
# Off: the tab is absent and the routes return 404.
DEVELOPER_SETTINGS_ENABLED = False

# With DEVELOPER_SETTINGS_ENABLED on, limits developer settings to staff (is_staff); everyone else
# gets what they would with it off.
DEVELOPER_SETTINGS_STAFF_ONLY = False

# A read-back mailbox for end-to-end tests on staging (powered_by/e2e_mailbox.py): keeps a copy
# of emails sent to addresses that TEST_MAILBOX_ADDRESS_REGEX matches in full, served by
# /api/test-mailbox/latest to requests carrying TEST_MAILBOX_TOKEN. Off unless both the flag and
# the token are set. The flag, the token and the regex come from the environment; the chart pins
# the flag off, and preprod and prod set it off explicitly. The TTL is fixed here.
TEST_MAILBOX_ENABLED = os.getenv("TEST_MAILBOX_ENABLED", "false").lower() == "true"
TEST_MAILBOX_TOKEN = os.getenv("TEST_MAILBOX_TOKEN") or None
TEST_MAILBOX_ADDRESS_REGEX = os.getenv("TEST_MAILBOX_ADDRESS_REGEX") or r"[^@\s]+@sefaria-e2e\.test"
TEST_MAILBOX_TTL_SECONDS = 60 * 60

# Who is told by email about each new Powered by Sefaria submission from developer settings, and each existing
# project made public there. Empty sends nothing; only prod sets it (envs/prod/helmrelease.yaml).
POWERED_BY_SUBMISSION_EMAIL = os.getenv("POWERED_BY_SUBMISSION_EMAIL", "")

# Where sync_registry_to_bigquery copies the API key registry and the developer answers (no key values, no personal
# data). Empty project or dataset: the sync is off. No credentials file: Application Default Credentials.
REGISTRY_BIGQUERY_PROJECT = os.getenv("REGISTRY_BIGQUERY_PROJECT", "")
REGISTRY_BIGQUERY_DATASET = os.getenv("REGISTRY_BIGQUERY_DATASET", "")
REGISTRY_BIGQUERY_LOCATION = os.getenv("REGISTRY_BIGQUERY_LOCATION", "US")
REGISTRY_BIGQUERY_CREDENTIALS_FILE = os.getenv("REGISTRY_BIGQUERY_CREDENTIALS_FILE", "")
# Comma-separated names of the tables to sync. Empty or unset: all six, developer_profiles included.
REGISTRY_BIGQUERY_TABLES = os.getenv("REGISTRY_BIGQUERY_TABLES", "")

# Elasticsearch index names, defaulted here (before local_settings is imported) so that a
# deployment whose local_settings.py predates one of these constants still boots. Without a
# default, an omitted name is simply undefined, and `global_settings`
# (sefaria/system/context_processors.py) raises NameError on *every* page render — a far
# worse failure than an unused index name. local_settings.py overrides these below when it
# defines them.
SEARCH_INDEX_NAME_TEXT = "text"
SEARCH_INDEX_NAME_SHEET = "sheet"
SEARCH_INDEX_NAME_TOPIC = "topic"
SEARCH_INDEX_NAME_BOOK = "book"
SEARCH_INDEX_NAME_CATEGORY = "category"

# Sefaria Social (the social/ app: social/README.md). Defaulted here, before
# local_settings is imported, so a local_settings.py without them still boots; these defaults turn
# both features off. See local_settings_example.py for what each one means.
SOCIAL_TOKEN_PRIVATE_KEYS = []
SOCIAL_TOKEN_ISSUER = ""
SOCIAL_TOKEN_LIFETIME_SECONDS = 600
USER_DELETED_WEBHOOK_URLS = []
USER_DELETED_WEBHOOK_SECRET = None
SOCIAL_INTERNAL_SECRET = None

# Whether this process sees records marked `unreleased` (Categories, Indexes, Versions,
# Links and their History). Set per environment, through local settings or the environment
# variable (e.g. a deployment's `web.localsettings`): only the staff site (preprod) sets it True.
# Never override it per process or script: the environment's caches must only ever hold one
# mode's view of the library.
SHOW_UNRELEASED_CONTENT = os.getenv("SHOW_UNRELEASED_CONTENT", "false").lower() == "true"

# Grab environment specific settings from a file which
# is left out of the repo.
if os.getenv("CI_RUN"):
    from sefaria.local_settings_ci import *
else:
    if os.path.isfile(os.path.join(os.path.dirname(__file__), "local_settings.py")):
        from sefaria.local_settings import *
    else:
        from sefaria.local_settings_example import *
if os.getenv("COOLIFY"):
    from sefaria.local_settings_coolify import *

# Relational text model (Mongo -> Postgres migration): adds the `text_model` database alias, app and router after the
# local settings, from TEXT_MODEL_DB_* environment variables, so local_settings.py needs no change. Off under CI_RUN
# and COOLIFY unless TEXT_MODEL_DB_ENABLED=1. See text_model/db_settings.py.
from text_model.db_settings import add_text_model_database

DATABASES, INSTALLED_APPS, DATABASE_ROUTERS = add_text_model_database(DATABASES, INSTALLED_APPS, DATABASE_ROUTERS)

# Where the text model is stored: "mongo" (default) or "postgres" (the `text_model` database), set by the
# TEXT_STORAGE_BACKEND environment variable. Under "postgres", a domain listed in TEXT_STORAGE_POSTGRES_DOMAINS reads and
# writes Postgres only; the other domains stay on Mongo until their slice lands. See text_model/backend.py.
TEXT_STORAGE_BACKEND = os.getenv("TEXT_STORAGE_BACKEND", "mongo")
# Domains whose Postgres implementation exists (a code fact, not an environment choice). "index": library metadata
# (Index, Term, TermScheme, NonUniqueTerm, Category), read-only (slice 1); "links": Link, LinkSet (slice 5), read-only.
# "topics": Topic, TopicSet, IntraTopicLink, RefTopicLink, TopicLinkType, TopicDataSource and their sets (slice 6),
# read-only, with the external resources (WebPage, WebSite, Manuscript(Page), Media, Guide, Passage); "lexicon":
# Lexicon, LexiconEntry and their sets (slice 7), read-only (WordForm stays on MongoDB: its table is not loaded).
TEXT_STORAGE_POSTGRES_DOMAINS = ("index", "version", "text", "availability", "links", "topics", "lexicon")
# On Postgres, text reads serve the stored rendering of each chunk-edition (`chunk_edition_html`, derived data kept
# by every text write and checked by `manage.py check_rendered_text`; complete-model.md Decided 65). Off
# (TEXT_RENDERED_CACHE=0): every string is rendered from STRING and its markup rows on read. See
# text_model/repository/text_plain.py.
TEXT_RENDERED_CACHE = os.getenv("TEXT_RENDERED_CACHE", "1") not in ("0", "false", "no")

# Listed after local settings are imported so CACHE can depend on DEBUG

WEBPACK_LOADER = {
    "DEFAULT": {
        "BUNDLE_DIR_NAME": "bundles/client/",  # must end with slash
        "STATS_FILE": relative_to_abs_path("../node/webpack-stats.client.json"),
        "POLL_INTERVAL": 0.1,
        "TIMEOUT": None,
        "CACHE": not DEBUG,
    },
    "SEFARIA_JS": {
        "BUNDLE_DIR_NAME": "bundles/sefaria/",  # must end with slash
        "STATS_FILE": relative_to_abs_path("../node/webpack-stats.sefaria.json"),
        "POLL_INTERVAL": 0.1,
        "TIMEOUT": None,
        "CACHE": not DEBUG,
    },
    "LINKER": {
        "BUNDLE_DIR_NAME": "bundles/linker.v3/",  # must end with slash
        "STATS_FILE": relative_to_abs_path("../node/webpack-stats.linker.v3.json"),
        "POLL_INTERVAL": 0.1,
        "TIMEOUT": None,
        "CACHE": not DEBUG,
    },
}

DATA_UPLOAD_MAX_MEMORY_SIZE = 24000000

BASE_DIR = os.path.dirname(os.path.dirname(__file__))

# django-allauth configuration (local_settings must be imported first for SSO vars)
ACCOUNT_AUTHENTICATION_METHOD = "email"
ACCOUNT_EMAIL_REQUIRED = True
ACCOUNT_USERNAME_REQUIRED = False
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_ADAPTER = "sso.adapters.SefariaAccountAdapter"
SOCIALACCOUNT_ADAPTER = "sso.adapters.SefariaSocialAccountAdapter"
SOCIALACCOUNT_EMAIL_AUTHENTICATION = True
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = True
# Env vars take precedence (production injects these via the deploy environment);
# fall back to the local_settings values imported above (used in local dev).
_APPLE_WEB_CLIENT_ID = os.environ.get("APPLE_SSO_CLIENT_ID") or APPLE_SSO_CLIENT_ID
_APPLE_NATIVE_BUNDLE_ID = os.environ.get("APPLE_SSO_IOS_BUNDLE_ID") or APPLE_SSO_IOS_BUNDLE_ID
SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {"client_id": os.environ.get("GOOGLE_SSO_CLIENT_ID") or GOOGLE_SSO_CLIENT_ID, "secret": "", "key": ""},
        "SCOPE": ["profile", "email"],
    },
    "apple": {
        "APP": {
            # allauth reads the accepted 'aud's from a comma-separated
            # client_id (AppleProvider.get_auds); there is no 'audience'
            # setting. Web ID first -- api calls use client_id.split(",")[0].
            "client_id": ",".join(filter(None, (_APPLE_WEB_CLIENT_ID, _APPLE_NATIVE_BUNDLE_ID))),
            # allauth's Apple client signs its own client-secret JWT from these:
            # 'secret' -> Key ID (JWT 'kid' header), 'key' -> Team ID (JWT 'iss' claim).
            "secret": os.environ.get("APPLE_SSO_KEY_ID") or APPLE_SSO_KEY_ID,
            "key": os.environ.get("APPLE_SSO_TEAM_ID") or APPLE_SSO_TEAM_ID,
            "settings": {
                "certificate_key": os.environ.get("APPLE_SSO_PRIVATE_KEY") or APPLE_SSO_PRIVATE_KEY,
            },
        },
    },
}
SOCIALACCOUNT_LOGIN_ON_GET = True
HEADLESS_ONLY = False
HEADLESS_FRONTEND_URLS = {"account_confirm_email": "/"}

ROOT_HOSTCONF = "sefaria.hosts"
DEFAULT_HOST = "library"
