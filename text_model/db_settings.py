"""
Database wiring for the relational text model, kept out of local_settings.py.

`sefaria/settings.py` calls `add_text_model_database()` once, after the local settings are imported. When the text
model is enabled it adds:

* a `text_model` database alias (Postgres), configured from `TEXT_MODEL_DB_*` environment variables, defaulting to the
  local database `sefaria_text_model` over the default socket with the current OS user;
* the `text_model` app to INSTALLED_APPS;
* `text_model.router.TextModelRouter` to DATABASE_ROUTERS.

Enabled by default, except under CI (`CI_RUN`) or Coolify (`COOLIFY`), where no such database is provisioned and
tests declaring `databases = "__all__"` would otherwise try to create a test copy of it. `TEXT_MODEL_DB_ENABLED`
(1/true/yes or 0/false/no) overrides the default either way. A `text_model` alias already defined by local settings
is kept as it is.

This module must not import Django models: it runs while settings are being built.
"""

import os

TEXT_MODEL_DB_ALIAS = "text_model"
TEXT_MODEL_APP = "text_model.apps.TextModelConfig"
TEXT_MODEL_ROUTER = "text_model.router.TextModelRouter"
DEFAULT_DB_NAME = "sefaria_text_model"

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off", ""}


def text_model_enabled(env=None) -> bool:
    env = os.environ if env is None else env
    explicit = env.get("TEXT_MODEL_DB_ENABLED")
    if explicit is not None:
        value = explicit.strip().lower()
        if value in _TRUE:
            return True
        if value in _FALSE:
            return False
        msg = f"TEXT_MODEL_DB_ENABLED must be one of {sorted(_TRUE | _FALSE)}, got {explicit!r}"
        raise ValueError(msg)
    return not (env.get("CI_RUN") or env.get("COOLIFY"))


def text_model_database_config(env=None) -> dict:
    """The Django DATABASES entry for the text model database, from TEXT_MODEL_DB_* environment variables."""
    env = os.environ if env is None else env
    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env.get("TEXT_MODEL_DB_NAME", DEFAULT_DB_NAME),
        "USER": env.get("TEXT_MODEL_DB_USER", ""),
        "PASSWORD": env.get("TEXT_MODEL_DB_PASSWORD", ""),
        "HOST": env.get("TEXT_MODEL_DB_HOST", ""),
        "PORT": env.get("TEXT_MODEL_DB_PORT", ""),
        "TEST": {"NAME": env.get("TEXT_MODEL_TEST_DB_NAME", f"test_{env.get('TEXT_MODEL_DB_NAME', DEFAULT_DB_NAME)}")},
    }


def add_text_model_database(databases, installed_apps, routers, env=None):
    """Return (databases, installed_apps, routers) with the text model added when it is enabled; inputs are not
    mutated."""
    if not text_model_enabled(env):
        return databases, installed_apps, routers
    databases = dict(databases)
    databases.setdefault(TEXT_MODEL_DB_ALIAS, text_model_database_config(env))
    installed_apps = tuple(installed_apps)
    if TEXT_MODEL_APP not in installed_apps and "text_model" not in installed_apps:
        installed_apps = (*installed_apps, TEXT_MODEL_APP)
    routers = list(routers)
    if TEXT_MODEL_ROUTER not in routers:
        routers.append(TEXT_MODEL_ROUTER)
    return databases, installed_apps, routers
