"""
GET /api/library-assistant (reader/views.py library_assistant_api): the new reader's source for the Library Assistant's token
and eligibility, the same rule and token as base_props.
"""

import json
from unittest.mock import patch

from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from sefaria.helper import library_assistant
from sefaria.model.user_profile import UserProfile
from sefaria.utils.chatbot import get_user_id_from_chatbot_user_token

# The view signs with reader.views.CHATBOT_USER_ID_SECRET, and no token is issued where that is unset (CI). The test sets its own.
SECRET = "library-assistant-api-test-secret"


class LibraryAssistantApiTest(TestCase):
    databases = "__all__"
    url = "/api/library-assistant"

    def setUp(self):
        self.user = create_test_user("la-api")
        purge_test_profiles(self.user)

    def tearDown(self):
        purge_test_profiles(self.user)

    def test_signed_out_gets_nothing(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(
            res.json(), {"enabled": False, "userToken": None, "isModerator": False, "floatingButtonHidden": False}
        )
        self.assertIn("no-store", res["Cache-Control"])

    def test_signed_in_without_the_assistant_gets_no_token(self):
        library_assistant.set_enabled(self.user, False)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.url).json()["userToken"], None)

    @patch("reader.views.CHATBOT_USER_ID_SECRET", SECRET)
    def test_signed_in_with_the_assistant_gets_a_token_naming_them(self):
        library_assistant.set_enabled(self.user, True)
        self.client.force_login(self.user)
        body = self.client.get(self.url).json()
        self.assertTrue(body["enabled"])
        self.assertEqual(get_user_id_from_chatbot_user_token(body["userToken"], SECRET), self.user.id)
        self.assertIn("private", self.client.get(self.url)["Cache-Control"])

    @patch("reader.views.CHATBOT_USER_ID_SECRET", SECRET)
    def test_the_saved_hide_ask_button_choice(self):
        library_assistant.set_enabled(self.user, True)
        self.client.force_login(self.user)
        self.assertFalse(self.client.get(self.url).json()["floatingButtonHidden"])
        res = self.client.post(
            "/api/profile", {"json": json.dumps({"settings": {library_assistant.FLOATING_BUTTON_HIDDEN_KEY: "true"}})}
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(self.client.get(self.url).json()["floatingButtonHidden"])

    @patch("reader.views.CHATBOT_USER_ID_SECRET", SECRET)
    def test_no_hidden_choice_while_the_assistant_is_off(self):
        library_assistant.set_enabled(self.user, False)
        profile = UserProfile(id=self.user.id)
        profile.update({"settings": {library_assistant.FLOATING_BUTTON_HIDDEN_KEY: True}})
        profile.save()
        self.client.force_login(self.user)
        self.assertFalse(self.client.get(self.url).json()["floatingButtonHidden"])

    def test_only_get(self):
        self.assertEqual(self.client.post(self.url).status_code, 405)
