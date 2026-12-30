"""The settings pages' data for Reader Next, /api/settings/state (reader/views.py, settings_state_api)."""

from django.test import Client, override_settings

from reader.tests.static_pages_test import SettingsPageTestCase

URL = "/api/settings/state"


@override_settings(DEVELOPER_SETTINGS_ENABLED=True)
class SettingsStateApiTest(SettingsPageTestCase):
    def state(self):
        self.client.force_login(self.user)
        response = self.client.get(URL)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_sends_what_the_settings_page_puts_in_its_props(self):
        props = self.props_for("/settings/account")
        state = self.state()

        self.assertEqual(state["account"], props["initialAccountSettings"])
        self.assertEqual(state["developer"], props["initialDeveloper"])
        self.assertTrue(state["developerAvailable"])
        self.assertEqual(state["email"], self.user.email)
        self.assertIsInstance(state["fullName"], str)

    def test_a_visitor_who_is_not_signed_in_gets_a_json_401(self):
        response = self.client.get(URL)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json(), {"error": "login_required"})

    def test_only_get(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.post(URL).status_code, 405)

    def test_no_cache_may_keep_any_answer(self):
        signed_out = Client().get(URL)
        self.client.force_login(self.user)
        for response in (signed_out, self.client.get(URL)):
            with self.subTest(status=response.status_code):
                self.assertIn("private", response["Cache-Control"])
                self.assertIn("no-store", response["Cache-Control"])
                self.assertIn("Cookie", response["Vary"])

    def test_the_voices_host_has_no_such_address(self):
        self.client.force_login(self.user)

        self.assertEqual(self.client.get(URL, HTTP_HOST="voices.localhost").status_code, 404)


@override_settings(DEVELOPER_SETTINGS_ENABLED=True, DEVELOPER_SETTINGS_STAFF_ONLY=True)
class SettingsStateApiStaffOnlyTest(SettingsPageTestCase):
    def test_only_staff_get_the_developer_state(self):
        self.client.force_login(self.user)
        state = self.client.get(URL).json()
        self.assertFalse(state["developerAvailable"])
        self.assertIsNone(state["developer"])

        self.user.is_staff = True
        self.user.save()
        state = self.client.get(URL).json()
        self.assertTrue(state["developerAvailable"])
        self.assertEqual(state["developer"]["projects"], [])


@override_settings(DEVELOPER_SETTINGS_ENABLED=False)
class SettingsStateApiWithoutDeveloperSettingsTest(SettingsPageTestCase):
    def test_there_is_no_developer_state(self):
        self.client.force_login(self.user)
        state = self.client.get(URL).json()

        self.assertFalse(state["developerAvailable"])
        self.assertIsNone(state["developer"])
        self.assertIn("libraryAssistantEnabled", state["account"])
