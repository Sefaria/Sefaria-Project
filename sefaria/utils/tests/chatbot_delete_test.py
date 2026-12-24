"""Account deletion asks the Library Assistant to delete the user's personalization data, and never
fails or waits long because the chatbot is down."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
import requests
import structlog
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from sefaria.utils import chatbot
from sefaria.utils.chatbot import (
    LA_ACCOUNT_DELETE_AUDIENCE,
    LA_ACCOUNT_DELETE_TIMEOUT,
    _decrypt_chatbot_user_token,
    _hash_user_id,
    delete_chatbot_personalization,
    get_user_id_from_chatbot_user_token,
)

SECRET = "a-long-random-chatbot-secret"
BASE = "https://chat.example.org/api/"
UID = 4242

pytestmark = pytest.mark.usefixtures("configured")


@pytest.fixture
def configured():
    with override_settings(CHATBOT_API_BASE_URL=BASE, CHATBOT_USER_ID_SECRET=SECRET):
        yield


@pytest.fixture
def post():
    with patch.object(chatbot.requests, "post") as mock:
        mock.return_value = MagicMock(status_code=200)
        yield mock


def test_posts_a_short_lived_delete_token_for_the_user(post):
    assert delete_chatbot_personalization(UID) is True

    (url,), kwargs = post.call_args
    assert url == "https://chat.example.org/api/v2/personalization/delete"
    assert kwargs["timeout"] == LA_ACCOUNT_DELETE_TIMEOUT
    assert kwargs["allow_redirects"] is False
    assert set(kwargs["json"]) == {"userId"}
    payload = _decrypt_chatbot_user_token(kwargs["json"]["userId"], SECRET)
    assert payload["id"] == _hash_user_id(UID)
    assert payload["user_id"] == UID
    assert payload["aud"] == LA_ACCOUNT_DELETE_AUDIENCE
    life = parse_datetime(payload["expiration"]) - timezone.now()
    assert timedelta(minutes=4) < life <= timedelta(minutes=5)


def test_the_delete_token_does_not_sign_in_at_sefaria(post):
    delete_chatbot_personalization(UID)
    token = post.call_args.kwargs["json"]["userId"]
    assert get_user_id_from_chatbot_user_token(token, SECRET) is None


@pytest.mark.parametrize(
    "outcome",
    [
        requests.Timeout("slow"),
        requests.ConnectionError("down"),
        MagicMock(status_code=503),
        MagicMock(status_code=500),
        MagicMock(status_code=404),
        MagicMock(status_code=302),
        ValueError("unexpected"),
    ],
    ids=["timeout", "connection", "503", "500", "404", "redirect", "other-error"],
)
def test_a_failure_returns_false_and_logs_a_retry_without_the_token(post, outcome):
    if isinstance(outcome, Exception):
        post.side_effect = outcome
    else:
        post.return_value = outcome

    with structlog.testing.capture_logs() as logs:
        assert delete_chatbot_personalization(UID) is False

    [entry] = [e for e in logs if e["event"] == "chatbot_personalization_delete_failed"]
    assert entry["uid"] == UID
    not_deployed = getattr(outcome, "status_code", None) == 404
    assert entry["log_level"] == ("warning" if not_deployed else "error")
    assert entry["retry"] == f"python manage.py delete_chatbot_personalization {UID}"
    token = post.call_args.kwargs["json"]["userId"]
    assert token not in repr(logs)


@pytest.mark.parametrize(
    "overrides",
    [
        {"CHATBOT_API_BASE_URL": ""},
        {"CHATBOT_USER_ID_SECRET": None},
        {"CHATBOT_USER_ID_SECRET": "secret", "DEBUG": False},
    ],
    ids=["no-url", "no-secret", "dev-secret-in-production"],
)
def test_skipped_without_a_call_when_not_configured(post, overrides):
    with override_settings(**overrides), structlog.testing.capture_logs() as logs:
        assert delete_chatbot_personalization(UID) is False
    post.assert_not_called()
    assert [e["event"] for e in logs] == ["chatbot_personalization_delete_skipped"]


def test_retry_command_reports_the_uids_that_failed(post):
    post.side_effect = [MagicMock(status_code=200), requests.Timeout("slow")]
    with pytest.raises(CommandError, match="Not deleted .*: 2$"):
        call_command("delete_chatbot_personalization", "1", "2")
    assert post.call_count == 2


def test_retry_command_succeeds(post, capsys):
    call_command("delete_chatbot_personalization", "1")
    assert "Deleted for 1 account(s)." in capsys.readouterr().out
