import sys
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

import pytest
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import resolve, reverse

sys._called_from_test = True


class StockAccountPagesTest(TestCase):
    """
    allauth's stock HTML pages under /accounts/ must not be reachable: Sefaria's /login and
    /register (with its captcha) are the only way in. The SSO providers' routes stay open.
    """

    def assert_redirects_to(self, response, target):
        self.assertEqual(response.status_code, 302)
        self.assertEqual(urlparse(response["Location"]).path, target)

    def test_stock_pages_redirect_to_login(self):
        for path in (
            "/accounts/",
            "/accounts/login/",
            "/accounts/logout/",
            "/accounts/inactive/",
            "/accounts/reauthenticate/",
            "/accounts/email/",
            "/accounts/confirm-email/",
            "/accounts/confirm-email/some-key/",
            "/accounts/password/change/",
            "/accounts/password/set/",
            "/accounts/password/reset/",
            "/accounts/password/reset/done/",
            "/accounts/password/reset/key/1-set-password/",
            "/accounts/password/reset/key/done/",
            "/accounts/login/code/confirm/",
            "/accounts/3rdparty/",
            "/accounts/3rdparty/login/cancelled/",
            "/accounts/3rdparty/login/error/",
            "/accounts/social/connections/",
        ):
            with self.subTest(path=path):
                self.assert_redirects_to(self.client.get(path), "/login")

    def test_stock_signup_pages_redirect_to_register(self):
        for path in ("/accounts/signup/", "/accounts/3rdparty/signup/", "/accounts/social/signup/"):
            with self.subTest(path=path):
                self.assert_redirects_to(self.client.get(path), "/register")

    def test_posting_to_stock_signup_creates_no_user(self):
        response = self.client.post(
            "/accounts/signup/",
            {"email": "bot@example.com", "password1": "a-Strong-pass-123", "password2": "a-Strong-pass-123"},
        )

        self.assert_redirects_to(response, "/register")
        self.assertFalse(User.objects.filter(email="bot@example.com").exists())

    def test_safe_next_is_kept(self):
        for path, target in (("/accounts/3rdparty/login/cancelled/", "/login"), ("/accounts/signup/", "/register")):
            with self.subTest(path=path):
                response = self.client.get(path, {"next": "/texts?tab=1"})
                self.assert_redirects_to(response, target)
                self.assertEqual(parse_qs(urlparse(response["Location"]).query)["next"], ["/texts?tab=1"])

    def test_offsite_next_is_dropped(self):
        response = self.client.get("/accounts/3rdparty/login/error/", {"next": "https://evil.example.com/"})

        self.assert_redirects_to(response, "/login")
        self.assertNotIn("next", parse_qs(urlparse(response["Location"]).query))

    def test_social_signup_page_is_logged(self):
        session = self.client.session
        session["socialaccount_sociallogin"] = {"account": {"provider": "apple"}}
        session.save()

        with patch("sso.views.logger") as mock_logger:
            self.assert_redirects_to(self.client.get("/accounts/3rdparty/signup/"), "/register")

        mock_logger.warning.assert_called_once()
        self.assertEqual(mock_logger.warning.call_args.kwargs["provider"], "apple")

    def test_plain_signup_page_is_not_logged(self):
        with patch("sso.views.logger") as mock_logger:
            self.client.get("/accounts/signup/")

        mock_logger.warning.assert_not_called()

    def test_provider_login_without_trailing_slash_is_sent_to_login(self):
        # Only the exact provider routes are served; the catch-all takes the slashless form before APPEND_SLASH can.
        self.assert_redirects_to(self.client.get("/accounts/google/login"), "/login")

    def test_posting_to_stock_password_reset_is_redirected(self):
        response = self.client.post("/accounts/password/reset/", {"email": "someone@example.com"})

        self.assert_redirects_to(response, "/login")


# Both site URLconfs (library and sheets) include the shared patterns; routing is by host.
URLCONFS = ["sefaria.urls_library", "sefaria.urls_sheets"]


@pytest.mark.parametrize("urlconf", URLCONFS)
@pytest.mark.parametrize(
    ("path", "url_name"),
    [
        ("/accounts/google/login/", "google_login"),
        ("/accounts/google/login/callback/", "google_callback"),
        ("/accounts/google/login/token/", "google_login_by_token"),
        ("/accounts/apple/login/", "apple_login"),
        ("/accounts/apple/login/callback/", "apple_callback"),
        ("/accounts/apple/login/callback/finish/", "apple_finish_callback"),
    ],
)
def test_sso_provider_routes_still_resolve_to_allauth(urlconf, path, url_name):
    assert resolve(path, urlconf=urlconf).url_name == url_name


@pytest.mark.parametrize("urlconf", URLCONFS)
@pytest.mark.parametrize(
    "url_name",
    [
        "account_login",
        "account_signup",
        "account_confirm_email",
        "socialaccount_login_cancelled",
        "socialaccount_signup",
    ],
)
def test_allauth_url_names_still_reverse(urlconf, url_name):
    # allauth reverses these internally during the SSO flow (e.g. a cancelled Apple sign-in).
    kwargs = {"key": "k"} if url_name == "account_confirm_email" else {}
    assert reverse(url_name, urlconf=urlconf, kwargs=kwargs).startswith("/accounts/")


@pytest.mark.parametrize("urlconf", URLCONFS)
def test_headless_routes_still_resolve(urlconf):
    assert resolve("/_allauth/browser/v1/config", urlconf=urlconf).url_name == "config"
