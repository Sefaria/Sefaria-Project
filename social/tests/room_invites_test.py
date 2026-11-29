import hashlib
import hmac
import json
import sys
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, override_settings

sys._called_from_test = True

from social import tasks
from social.room_invites import MAX_BODY_BYTES, room_invite, room_link

SECRET = "test-internal-secret"
ROOM = "0b6f8f7e-3f43-4a36-9b8e-7e1f6c2a9d10"
DOMAINS = {"en": {"library": "https://www.sefaria.test"}, "he": {"library": "https://www.sefaria.test.il"}}


def _sign(body: bytes, secret: str = SECRET) -> str:
    return "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def _payload(**over):
    p = {"email": "new@example.org", "room_id": ROOM, "room_title": "Daf Yomi", "inviter_name": "Rachel", "lang": "en"}
    p.update(over)
    return p


@override_settings(
    SOCIAL_INTERNAL_SECRET=SECRET,
    DOMAIN_MODULES=DOMAINS,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="Sefaria <hello@sefaria.org>",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
@patch("sefaria.settings.CELERY_ENABLED", False)
class RoomInviteTest(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        cache.clear()

    def _post(self, payload, signature=None, raw=None):
        body = raw if raw is not None else json.dumps(payload).encode()
        headers = {} if signature is False else {"HTTP_X_SEFARIA_SIGNATURE": signature or _sign(body)}
        request = self.factory.post(
            "/api/social/internal/room-invites", data=body, content_type="application/json", **headers
        )
        return room_invite(request)

    @patch("social.room_invites.get_user")
    def test_an_active_account_answers_its_id_and_sends_nothing(self, get_user):
        get_user.return_value = User(pk=4242, is_active=True)
        response = self._post(_payload(email=" Ben@Example.org "))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content), {"user_id": 4242})
        self.assertEqual(response["Cache-Control"], "no-store")
        get_user.assert_called_once_with("Ben@Example.org")
        self.assertEqual(mail.outbox, [])

    @patch("social.room_invites.get_user")
    def test_an_address_without_an_account_is_emailed_once_a_day_with_the_room_link(self, get_user):
        get_user.side_effect = User.DoesNotExist
        response = self._post(_payload(inviter_name="Rachel <b>Cohen</b>", room_title='Daf "Yomi" & more\nBcc: x'))
        self.assertEqual(response.status_code, 202)
        self.assertEqual(json.loads(response.content), {"emailed": True})
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["new@example.org"])
        self.assertEqual(message.from_email, "Sefaria <hello@sefaria.org>")
        self.assertNotIn("\n", message.subject)
        self.assertIn("invited you to learn in", message.subject)
        self.assertIn("Rachel <b>Cohen</b>", message.subject, "a subject is plain text, not HTML")
        self.assertIn(f"https://www.sefaria.test/social/r/{ROOM}", message.body)
        html = message.alternatives[0][0]
        self.assertIn("Rachel &lt;b&gt;Cohen&lt;/b&gt;", html)
        self.assertNotIn("<b>Cohen", html)
        self.assertIn(f'href="https://www.sefaria.test/social/r/{ROOM}"', html)
        # The same address again that day: answered the same, nothing sent.
        self.assertEqual(self._post(_payload(email="NEW@example.org")).status_code, 202)
        self.assertEqual(len(mail.outbox), 1)

    @patch("social.room_invites.get_user")
    def test_a_deactivated_account_is_emailed_instead(self, get_user):
        get_user.return_value = User(pk=4242, is_active=False)
        self.assertEqual(self._post(_payload(email="gone@example.org")).status_code, 202)
        self.assertEqual(len(mail.outbox), 1)

    @patch("social.room_invites.get_user")
    def test_hebrew_uses_the_hebrew_domain(self, get_user):
        get_user.side_effect = User.DoesNotExist
        self._post(_payload(email="he@example.org", lang="he"))
        self.assertIn(f"https://www.sefaria.test.il/social/r/{ROOM}", mail.outbox[0].body)
        self.assertEqual(room_link(ROOM, "fr"), f"https://www.sefaria.test/social/r/{ROOM}")

    @patch("social.room_invites.get_user")
    def test_a_missing_or_wrong_signature_is_refused_before_anything_is_read(self, get_user):
        self.assertEqual(self._post(_payload(), signature=False).status_code, 401)
        self.assertEqual(self._post(_payload(), signature="sha256=" + "0" * 64).status_code, 401)
        body = json.dumps(_payload()).encode()
        self.assertEqual(self._post(None, signature=_sign(body, "other-secret"), raw=body).status_code, 401)
        get_user.assert_not_called()
        self.assertEqual(mail.outbox, [])

    @patch("social.room_invites.get_user")
    def test_bad_bodies_are_refused(self, get_user):
        self.assertEqual(self._post(None, raw=b"x" * (MAX_BODY_BYTES + 1)).status_code, 400)
        self.assertEqual(self._post(None, raw=b"not json").status_code, 400)
        self.assertEqual(self._post(["a@example.org"]).status_code, 400)
        for bad in (
            {"email": ""},
            {"email": 42},
            {"email": "not-an-email"},
            {"room_id": "../../evil"},
            {"room_id": "https://evil.example/x"},
            {"room_title": ""},
            {"inviter_name": None},
            {"lang": "fr"},
        ):
            self.assertEqual(self._post(_payload(**bad)).status_code, 400, bad)
        get_user.assert_not_called()

    def test_get_is_not_allowed(self):
        self.assertEqual(room_invite(self.factory.get("/api/social/internal/room-invites")).status_code, 405)

    @override_settings(SOCIAL_INTERNAL_SECRET=None)
    def test_without_a_secret_it_answers_503(self):
        self.assertEqual(self._post(_payload()).status_code, 503)

    def test_the_route_is_under_api_social_internal(self):
        from django.urls import resolve

        self.assertIs(resolve("/api/social/internal/room-invites").func, room_invite)


@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RoomInvitationEmailTaskTest(SimpleTestCase):
    def test_it_renders_hebrew_right_to_left(self):
        tasks.send_room_invitation_email("he@example.org", "רחל", "דף יומי", f"https://x.test/social/r/{ROOM}", "he")
        message = mail.outbox[0]
        self.assertIn("רחל", message.subject)
        self.assertIn('dir="rtl"', message.alternatives[0][0])

    def test_without_an_inviter_name_it_still_reads(self):
        tasks.send_room_invitation_email("a@example.org", "", "Daf Yomi", f"https://x.test/social/r/{ROOM}", "en")
        self.assertTrue(mail.outbox[0].subject.startswith("You're invited to learn in Daf Yomi"))
