"""The text model database wiring (no database needed)."""

import pytest

from text_model.db_settings import (
    TEXT_MODEL_APP,
    TEXT_MODEL_ROUTER,
    add_text_model_database,
    text_model_database_config,
    text_model_enabled,
)

BASE = ({"default": {"ENGINE": "django.db.backends.sqlite3"}}, ("django_topics",), ["other.Router"])


def test_defaults_to_local_database():
    config = text_model_database_config({})
    assert config["ENGINE"] == "django.db.backends.postgresql"
    assert config["NAME"] == "sefaria_text_model"
    assert config["HOST"] == ""


def test_environment_overrides():
    config = text_model_database_config(
        {"TEXT_MODEL_DB_NAME": "x", "TEXT_MODEL_DB_HOST": "db", "TEXT_MODEL_DB_PORT": "6"}
    )
    assert (config["NAME"], config["HOST"], config["PORT"]) == ("x", "db", "6")
    assert config["TEST"]["NAME"] == "test_x"


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({}, True),
        ({"CI_RUN": "1"}, False),
        ({"COOLIFY": "1"}, False),
        ({"CI_RUN": "1", "TEXT_MODEL_DB_ENABLED": "true"}, True),
        ({"TEXT_MODEL_DB_ENABLED": "0"}, False),
    ],
)
def test_enabled(env, expected):
    assert text_model_enabled(env) is expected


def test_invalid_flag():
    with pytest.raises(ValueError):
        text_model_enabled({"TEXT_MODEL_DB_ENABLED": "maybe"})


def test_adds_alias_app_and_router_without_touching_default():
    databases, apps, routers = add_text_model_database(*BASE, env={})
    assert databases["default"] == BASE[0]["default"]
    assert databases["text_model"]["NAME"] == "sefaria_text_model"
    assert apps[-1] == TEXT_MODEL_APP
    assert routers == ["other.Router", TEXT_MODEL_ROUTER]
    assert "text_model" not in BASE[0]


def test_disabled_changes_nothing():
    assert add_text_model_database(*BASE, env={"TEXT_MODEL_DB_ENABLED": "no"}) == BASE


def test_alias_from_local_settings_is_kept():
    databases = {**BASE[0], "text_model": {"NAME": "mine"}}
    result, _, _ = add_text_model_database(databases, BASE[1], BASE[2], env={})
    assert result["text_model"] == {"NAME": "mine"}
