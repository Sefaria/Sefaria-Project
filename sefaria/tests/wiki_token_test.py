"""POST /api/wiki/token (wiki/views.py). Here, not in wiki/, because CI runs ./sefaria."""

import json
import sys
from unittest.mock import patch

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from jwt.algorithms import RSAAlgorithm

sys._called_from_test = True

from sefaria.utils.chatbot import MCP_LOGIN_TOKEN_AUDIENCE, MCP_TOKEN_AUDIENCE, build_chatbot_user_token
from wiki import views

TOKEN_URL = "/api/wiki/token"
JWKS_URL = "/.well-known/sefaria-social-jwks.json"
ISSUER = "https://www.example.test"
CHATBOT_SECRET = "test-chatbot-secret"
MCP_SECRET = "test-user-mcp-secret"
# Generated for each run; never a real key.
PEM = (
    rsa.generate_private_key(public_exponent=65537, key_size=2048)
    .private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    .decode("ascii")
)
LOCMEM_CACHE = {
    alias: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"wiki-token-tests-{alias}"}
    for alias in ("default", "shared")
}


@override_settings(
    SOCIAL_TOKEN_PRIVATE_KEYS=[{"kid": "current", "pem": PEM}],
    SOCIAL_TOKEN_ISSUER=ISSUER,
    CHATBOT_USER_ID_SECRET=CHATBOT_SECRET,
    MCP_TOKEN_SECRET=MCP_SECRET,
    CACHES=LOCMEM_CACHE,
)
@patch("wiki.views.public_user_data", return_value={"name": " Test Person ", "imageUrl": ""})
class WikiTokenViewTest(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.user = User.objects.create_user(username="wiki@test.com", email="wiki@test.com", password="pw")

    def _post(self, aud=MCP_TOKEN_AUDIENCE, ttl_hours=5 / 60):
        # enforce_csrf_checks: an mcp token must not need a CSRF token.
        token = build_chatbot_user_token(self.user.id, MCP_SECRET, ttl_hours=ttl_hours, aud=aud)
        return Client(enforce_csrf_checks=True).post(TOKEN_URL, HTTP_X_SESSION_ID=token)

    def _claims(self, token, audience="torah-wiki"):
        jwk = Client().get(JWKS_URL).json()["keys"][0]
        self.assertEqual(jwt.get_unverified_header(token), {"alg": "RS256", "kid": jwk["kid"], "typ": "JWT"})
        key = RSAAlgorithm.from_jwk(json.dumps(jwk))
        return jwt.decode(token, key, algorithms=["RS256"], audience=audience, issuer=ISSUER)

    def test_an_mcp_token_gets_a_wiki_token_that_the_published_key_verifies(self, _profile):
        res = self._post()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Cache-Control"], "no-store")
        body = res.json()
        self.assertEqual(set(body), {"token", "expires_at"})
        claims = self._claims(body["token"])
        self.assertEqual(claims["exp"], body["expires_at"])
        self.assertEqual(claims["exp"] - claims["iat"], 600)
        self.assertTrue(claims.pop("jti"))
        del claims["iat"], claims["exp"]
        self.assertEqual(
            claims,
            {
                "iss": ISSUER,
                "aud": "torah-wiki",
                "sub": str(self.user.id),
                "name": "Test Person",
                "scope": "wiki:read wiki:write",
                "client_id": "sefaria-mcp",
            },
        )

    def test_staff_get_no_wider_scope(self, _profile):
        self.user.is_staff = True
        self.user.save()
        self.assertEqual(self._claims(self._post().json()["token"])["scope"], "wiki:read wiki:write")

    def test_a_wiki_token_is_not_a_social_token(self, _profile):
        with self.assertRaises(jwt.InvalidAudienceError):
            self._claims(self._post().json()["token"], audience="sefaria-social")

    def test_a_signed_in_browser_is_refused(self, _profile):
        client = Client()
        client.force_login(self.user)
        res = client.post(TOKEN_URL)
        self.assertEqual((res.status_code, res.json()), (401, {"error": "auth.not_authenticated"}))

    def test_signed_out_and_other_tokens_are_refused(self, _profile):
        self.assertEqual(Client().post(TOKEN_URL).status_code, 401)
        chatbot_token = build_chatbot_user_token(self.user.id, CHATBOT_SECRET)
        self.assertEqual(Client().post(TOKEN_URL, HTTP_X_SESSION_ID=chatbot_token).status_code, 401)
        # Not accepted by the middleware, so the request is signed out and CSRF refuses it first.
        self.assertEqual(self._post(aud=MCP_LOGIN_TOKEN_AUDIENCE).status_code, 403)
        self.assertEqual(self._post(ttl_hours=-1).status_code, 403)

    def test_a_closed_account_is_refused(self, _profile):
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self._post().status_code, 403)

    def test_get_is_not_allowed(self, _profile):
        self.assertEqual(Client().get(TOKEN_URL).status_code, 405)

    @override_settings(SOCIAL_TOKEN_PRIVATE_KEYS=[])
    def test_503_without_keys(self, _profile):
        res = self._post()
        self.assertEqual((res.status_code, res.json()), (503, {"error": "wiki_token_not_configured"}))

    def test_rate_limited_per_user(self, _profile):
        with patch.object(views, "WIKI_TOKEN_RATE_LIMIT", 2):
            responses = [self._post() for _ in range(3)]
        self.assertEqual([r.status_code for r in responses], [200, 200, 429])
        self.assertEqual(responses[2]["Retry-After"], "60")
