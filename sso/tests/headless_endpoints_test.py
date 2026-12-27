import copy
import json
import sys
from unittest.mock import patch

import pytest
from allauth.socialaccount.adapter import get_adapter as get_social_adapter
from allauth.socialaccount.models import SocialAccount
from allauth.socialaccount.providers.google.provider import GoogleProvider
from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import resolve

sys._called_from_test = True

HEADLESS_CLIENTS = ("browser", "app")
TEST_GOOGLE_CLIENT_ID = "test-google-client-id"


def _providers_with_google_client_id():
    providers = copy.deepcopy(settings.SOCIALACCOUNT_PROVIDERS)
    providers["google"]["APP"]["client_id"] = TEST_GOOGLE_CLIENT_ID
    return providers


URLCONFS = ["sefaria.urls_library", "sefaria.urls_sheets"]


def _post_json(client, path, body):
    return client.post(path, data=json.dumps(body), content_type="application/json")


def _google_sociallogin(email, uid):
    request = RequestFactory().get("/")
    provider = get_social_adapter(request).get_provider(request, "google")
    return provider.sociallogin_from_response(
        request,
        {"sub": uid, "email": email, "email_verified": True, "given_name": "New", "family_name": "User"},
    )


def _skip_new_user_side_effects(test_func):
    # SefariaSocialAccountAdapter.save_user's MongoDB profile, Gravatar and CRM calls are covered in adapters_test.py.
    for target in (
        "sso.adapters.UserProfile",
        "sso.adapters.import_gravatar",
        "sso.adapters.CrmMediator",
        "sso.adapters.dispatch_copy_learning_level_from_ac",
    ):
        test_func = patch(target)(test_func)
    return test_func


class HeadlessEmailSignupClosedTest(TestCase):
    """allauth's headless API must not create email/password accounts: only /register (with its captcha) does."""

    def test_signup_is_refused_for_both_clients(self):
        for client_type in HEADLESS_CLIENTS:
            with self.subTest(client=client_type):
                email = f"bot-{client_type}@example.com"
                response = _post_json(
                    Client(),
                    f"/_allauth/{client_type}/v1/auth/signup",
                    {"email": email, "password": "a-Strong-pass-123"},
                )

                self.assertEqual(response.status_code, 404)
                self.assertFalse(User.objects.filter(email=email).exists())

    def test_config_reports_signup_closed(self):
        response = Client().get("/_allauth/browser/v1/config")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["data"]["account"]["is_open_for_signup"])


class HeadlessEmailPasswordEndpointsTest(TestCase):
    BLOCKED = (
        "auth/signup",
        "auth/login",
        "auth/code/confirm",
        "auth/reauthenticate",
        "auth/password/request",
        "auth/password/reset",
        "auth/email/verify",
        "auth/email/verify/resend",
        "auth/phone/verify",
        "account/password/change",
        "account/email",
        "account/phone",
        "config/",
        "auth/session/extra",
        "auth/some-future-endpoint",
    )

    def test_email_password_endpoints_are_not_served(self):
        for client_type in HEADLESS_CLIENTS:
            for endpoint in self.BLOCKED:
                with self.subTest(client=client_type, endpoint=endpoint):
                    response = _post_json(Client(), f"/_allauth/{client_type}/v1/{endpoint}", {})
                    self.assertEqual(response.status_code, 404)

    def test_headless_password_login_does_not_log_in(self):
        User.objects.create_user(username="a@test.com", email="a@test.com", password="pass123")
        client = Client()

        response = _post_json(client, "/_allauth/browser/v1/auth/login", {"email": "a@test.com", "password": "pass123"})

        self.assertEqual(response.status_code, 404)
        self.assertNotIn("_auth_user_id", client.session)


@pytest.mark.parametrize("urlconf", URLCONFS)
@pytest.mark.parametrize("client_type", HEADLESS_CLIENTS)
@pytest.mark.parametrize(
    ("endpoint", "url_name"),
    [
        ("config", "config"),
        ("auth/session", "current_session"),
        ("auth/provider/redirect", "redirect_to_provider"),
        ("auth/provider/token", "provider_token"),
        ("auth/provider/signup", "provider_signup"),
        ("account/providers", "manage_providers"),
    ],
)
def test_sso_headless_endpoints_still_resolve_to_allauth(urlconf, client_type, endpoint, url_name):
    assert resolve(f"/_allauth/{client_type}/v1/{endpoint}", urlconf=urlconf).url_name == url_name


class SsoSignupStillOpenTest(TestCase):
    """
    allauth's social signup asks SefariaSocialAccountAdapter.is_open_for_signup, which by default would defer to
    the account adapter that now refuses signups. These run allauth's real login flow with only the provider's
    token check mocked, so a brand-new Google user must still get an account.
    """

    @_skip_new_user_side_effects
    def test_new_google_user_signs_up_through_sefaria_mobile_endpoint(self, *_mocks):
        sociallogin = _google_sociallogin("new-mobile@test.com", uid="google-new-1")

        with patch("sso.views.get_social_adapter") as mock_get_adapter:
            mock_get_adapter.return_value.get_provider.return_value.verify_token.return_value = sociallogin
            response = _post_json(Client(), "/api/auth/google/mobile", {"id_token": "valid"})

        self.assertEqual(response.status_code, 200)
        self.assertIn("access", response.json())
        self.assertTrue(SocialAccount.objects.filter(provider="google", uid="google-new-1").exists())

    @_skip_new_user_side_effects
    def test_new_google_user_signs_up_through_headless_provider_token(self, *_mocks):
        with override_settings(SOCIALACCOUNT_PROVIDERS=_providers_with_google_client_id()):
            sociallogin = _google_sociallogin("new-headless@test.com", uid="google-new-2")
            with patch.object(GoogleProvider, "verify_token", return_value=sociallogin):
                response = _post_json(
                    Client(),
                    "/_allauth/app/v1/auth/provider/token",
                    {
                        "provider": "google",
                        "process": "login",
                        "token": {"client_id": TEST_GOOGLE_CLIENT_ID, "id_token": "valid"},
                    },
                )

        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(User.objects.filter(email="new-headless@test.com").exists())
        self.assertTrue(SocialAccount.objects.filter(provider="google", uid="google-new-2").exists())
