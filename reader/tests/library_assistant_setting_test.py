import json
from unittest import mock

import pytest
from django.contrib.auth.models import AnonymousUser
from django.http import JsonResponse
from django.test import SimpleTestCase, TestCase

from reader.conftest import create_test_user, make_profile_missing_la_setting, page_props, purge_test_profiles
from reader.models import UserExperimentSettings, _set_user_experiments
from reader.views import chatbot_access_props
from sefaria.helper import library_assistant
from sefaria.helper.library_assistant import SETTING_KEY
from sefaria.model.user_profile import UserProfile
from sefaria.system.context_processors import chatbot_user_token
from sefaria.system.database import db


class LibraryAssistantUserTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("la")
        purge_test_profiles(self.user)

    def tearDown(self):
        purge_test_profiles(self.user)
        UserExperimentSettings.objects.filter(user=self.user).delete()

    def stored_setting(self):
        profile = db.profiles.find_one({"id": self.user.id}) or {}
        return profile.get("settings", {}).get(SETTING_KEY, "<absent>")

    def enroll_in_experiments(self, experiments):
        """Put the user on the whitelist exactly as the opt-in paths do."""
        with mock.patch("reader.models.dispatch_chatbot_opt_in_webhook"):
            _set_user_experiments(self.user, experiments)

    def post_profile(self, payload):
        self.client.force_login(self.user)
        return self.client.post("/api/profile", {"json": json.dumps(payload)})

    def post_setting(self, value):
        return self.post_profile({"settings": {SETTING_KEY: value}})


class ProfileCreationTest(LibraryAssistantUserTestCase):
    """
    The key is written at the single point every profile-creation path passes
    through: UserProfile.__init__, when no stored doc exists yet.
    """

    def test_new_profile_is_created_with_the_setting_on(self):
        UserProfile(id=self.user.id)

        self.assertIs(self.stored_setting(), True)


class ProfileApiTest(LibraryAssistantUserTestCase):
    """
    /api/profile is the settings page's write path and a public endpoint.
    """

    def test_toggle_off_persists_and_disables(self):
        self.post_setting(False)

        self.assertIs(self.stored_setting(), False)
        self.assertFalse(library_assistant.is_enabled(UserProfile(id=self.user.id)))

    def test_toggle_back_on(self):
        self.post_setting(False)
        self.post_setting(True)

        self.assertIs(self.stored_setting(), True)
        self.assertTrue(library_assistant.is_enabled(UserProfile(id=self.user.id)))

    def test_posted_string_false_is_not_truthy(self):
        self.post_setting("false")

        self.assertIs(self.stored_setting(), False)
        self.assertFalse(library_assistant.is_enabled(UserProfile(id=self.user.id)))

    def test_other_settings_are_untouched_by_the_toggle(self):
        profile = UserProfile(id=self.user.id)
        profile.update({"settings": {"interface_language": "hebrew"}})
        profile.save()

        self.post_setting(False)

        self.assertEqual(UserProfile(id=self.user.id).settings.get("interface_language"), "hebrew")

    def test_saving_unrelated_settings_leaves_a_legacy_user_alone(self):
        # On through the pre-migration rule, with no setting key of their own. Saving
        # something else must not write a value for them.
        self.enroll_in_experiments(True)
        make_profile_missing_la_setting(self.user)

        self.post_profile({"settings": {"interface_language": "hebrew"}})

        self.assertEqual(self.stored_setting(), "<absent>")
        self.assertTrue(library_assistant.is_enabled(UserProfile(id=self.user.id)))


class ProfileSyncApiTest(LibraryAssistantUserTestCase):
    """
    /api/profile/sync is the mobile app's settings write path — also public.
    """

    url = "/api/profile/sync"

    def sync_settings(self, settings, time_stamp=1):
        self.client.force_login(self.user)
        return self.client.post(
            self.url,
            {
                "settings": json.dumps({**settings, "time_stamp": time_stamp}),
            },
        )

    @pytest.mark.needs_corpus  # hint="uid_1_server_time_stamp_1" (reader/views.py profile_sync) is ignored by mongomock
    def test_posted_string_false_is_not_truthy(self):
        self.sync_settings({SETTING_KEY: "false"})

        self.assertIs(self.stored_setting(), False)
        self.assertFalse(library_assistant.is_enabled(UserProfile(id=self.user.id)))

    @pytest.mark.needs_corpus  # hint="uid_1_server_time_stamp_1" is ignored by mongomock
    def test_toggle_on_persists(self):
        self.sync_settings({SETTING_KEY: True})

        self.assertIs(self.stored_setting(), True)


class ScriptTagGateTest(LibraryAssistantUserTestCase):
    """
    The assistant bundle is injected by templates/base.html from the chatbot_user_token
    context processor.
    """

    def context(self):
        request = mock.Mock()
        request.user = self.user
        request.path = "/Genesis.1"  # the @user_only decorator skips /api/ and friends
        request.GET = {}
        request.session = {}
        return chatbot_user_token(request)

    def test_absent_setting_keeps_todays_behavior(self):
        # Never enrolled: no script, exactly as before the setting existed.
        make_profile_missing_la_setting(self.user)

        self.assertIsNone(self.context()["chatbot_script_url"])

    def test_legacy_enrolled_user_still_gets_the_script(self):
        self.enroll_in_experiments(True)
        make_profile_missing_la_setting(self.user)

        self.assertIsNotNone(self.context()["chatbot_script_url"])

    def test_legacy_opt_out_still_gets_nothing(self):
        self.enroll_in_experiments(False)
        make_profile_missing_la_setting(self.user)

        self.assertIsNone(self.context()["chatbot_script_url"])

    def test_setting_on_gets_the_script_without_any_enrollment(self):
        library_assistant.set_enabled(self.user, True)

        self.assertIsNotNone(self.context()["chatbot_script_url"])

    def test_setting_off_beats_legacy_enrollment(self):
        self.enroll_in_experiments(True)
        library_assistant.set_enabled(self.user, False)

        self.assertIsNone(self.context()["chatbot_script_url"])


class AccountSettingsPageTest(LibraryAssistantUserTestCase):
    """
    The toggle is available to every logged-in user, and the settings page renders the
    effective value into its props.
    """

    url = "/settings/account"

    def account_props(self):
        self.client.force_login(self.user)
        html = self.client.get(self.url).content.decode("utf-8")
        return page_props(html)["initialAccountSettings"]

    def test_toggle_value_is_in_the_page_props(self):
        self.assertIn("libraryAssistantEnabled", self.account_props())

    def test_never_enrolled_user_sees_off(self):
        make_profile_missing_la_setting(self.user)

        self.assertIs(self.account_props()["libraryAssistantEnabled"], False)

    def test_legacy_enrolled_user_sees_on(self):
        self.enroll_in_experiments(True)
        make_profile_missing_la_setting(self.user)

        self.assertIs(self.account_props()["libraryAssistantEnabled"], True)

    def test_setting_beats_legacy_enrollment_in_the_rendered_value(self):
        self.enroll_in_experiments(True)
        library_assistant.set_enabled(self.user, False)

        self.assertIs(self.account_props()["libraryAssistantEnabled"], False)


class LibraryAssistantSettingsPageTest(LibraryAssistantUserTestCase):
    """
    The Library Assistant tab is a tab of the settings page, for every signed-in user. menu_page is
    replaced by a view that hands back what it was given, so these run without the library's TOC.
    """

    url = "/settings/library-assistant"

    def setUp(self):
        super().setUp()
        patcher = mock.patch(
            "reader.views.menu_page",
            side_effect=lambda request, props, page, title, desc: JsonResponse(
                {"props": props, "page": page, "title": title, "desc": desc}
            ),
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def page(self, url=None):
        self.client.force_login(self.user)
        return self.client.get(url or self.url)

    def test_requires_login(self):
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertIn("login", response["Location"])

    def test_opens_the_library_assistant_tab(self):
        page = self.page().json()

        self.assertEqual(page["props"]["initialSettingsTab"], "library-assistant")
        self.assertEqual(page["page"], "settings")
        self.assertEqual(page["title"], "Library Assistant Settings")
        self.assertIn("libraryAssistantEnabled", page["props"]["initialAccountSettings"])

    def test_trailing_slash_opens_the_same_tab(self):
        response = self.page(self.url + "/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["props"]["initialSettingsTab"], "library-assistant")

    def test_does_not_start_the_assistant_closed(self):
        self.assertNotIn("chatbotStartClosed", self.page().json()["props"])

    def test_toggle_value_is_the_effective_one(self):
        self.enroll_in_experiments(True)
        make_profile_missing_la_setting(self.user)

        props = self.page().json()["props"]

        self.assertIs(props["initialAccountSettings"]["libraryAssistantEnabled"], True)


class LoggedOutVisitorTest(TestCase):
    """
    Logged-out visitors get the assistant unless the remote config switch
    feature.chatbot.anonymous_enabled is set to false.
    """

    def request(self):
        request = mock.Mock()
        request.user = AnonymousUser()
        request.path = "/Genesis.1"  # the @user_only decorator skips /api/ and friends
        request.GET = {}
        request.session = {}
        return request

    def switch(self, **values):
        cache = mock.Mock()
        cache.get.side_effect = lambda key, default=None: values.get(key, default)
        return mock.patch("sefaria.helper.library_assistant.remoteConfigCache", cache)

    def test_gets_the_script_and_the_assistant_without_a_token(self):
        with self.switch():
            self.assertIsNotNone(chatbot_user_token(self.request())["chatbot_script_url"])
            props = chatbot_access_props(self.request(), None)
        self.assertTrue(props["chatbot_enabled"])
        self.assertIsNone(props["chatbot_user_token"])

    def test_switch_off_gets_nothing(self):
        with self.switch(**{library_assistant.CHATBOT_ANONYMOUS_ENABLED: False}):
            self.assertIsNone(chatbot_user_token(self.request())["chatbot_script_url"])
            props = chatbot_access_props(self.request(), None)
        self.assertFalse(props["chatbot_enabled"])
        self.assertIsNone(props["chatbot_user_token"])

    def test_gets_the_free_answer_limit_for_analytics(self):
        with self.switch(**{library_assistant.CHATBOT_ANONYMOUS_FREE_ANSWERS: 2}):
            props = chatbot_access_props(self.request(), None)
        self.assertEqual(props["chatbot_anon_free_answers"], 2)

    def test_no_limit_set_means_none_passed(self):
        with self.switch():
            props = chatbot_access_props(self.request(), None)
        self.assertIsNone(props["chatbot_anon_free_answers"])


class LoggedInFreeAnswerLimitTest(LibraryAssistantUserTestCase):
    def test_a_logged_in_user_gets_no_free_answer_limit(self):
        request = mock.Mock()
        request.user = self.user
        cache = mock.Mock()
        cache.get.side_effect = lambda key, default=None: (
            2 if key == library_assistant.CHATBOT_ANONYMOUS_FREE_ANSWERS else default
        )
        with mock.patch("sefaria.helper.library_assistant.remoteConfigCache", cache):
            props = chatbot_access_props(request, UserProfile(id=self.user.id))
        self.assertNotIn("chatbot_anon_free_answers", props)


class FloatingButtonHiddenTest(LibraryAssistantUserTestCase):
    """
    The assistant's "Hide Ask button" switch, saved to the account through /api/profile
    and passed back to the widget as `chatbot_hide_launcher`.
    """

    KEY = library_assistant.FLOATING_BUTTON_HIDDEN_KEY

    def access_props(self):
        request = mock.Mock()
        request.user = self.user
        return chatbot_access_props(request, UserProfile(id=self.user.id))

    def post_hidden(self, value):
        return self.post_profile({"settings": {self.KEY: value}})

    def test_not_hidden_until_the_user_hides_it(self):
        self.post_setting(True)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], False)

    def test_hiding_is_saved_and_passed_to_the_assistant(self):
        self.post_setting(True)
        self.post_hidden(True)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], True)

    def test_showing_again(self):
        self.post_setting(True)
        self.post_hidden(True)
        self.post_hidden(False)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], False)

    def test_posted_string_false_is_not_truthy(self):
        self.post_setting(True)
        self.post_hidden("false")

        self.assertIs(UserProfile(id=self.user.id).settings.get(self.KEY), False)

    def test_hiding_the_button_leaves_the_assistant_on(self):
        self.post_setting(True)
        self.post_hidden(True)

        self.assertIs(self.stored_setting(), True)

    def test_not_passed_when_the_assistant_is_off(self):
        self.post_setting(False)

        self.assertNotIn("chatbot_hide_launcher", self.access_props())

    def test_turning_the_assistant_back_on_shows_the_button(self):
        self.post_setting(True)
        self.post_hidden(True)
        self.post_setting(False)
        self.post_setting(True)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], False)

    def test_turning_back_on_wins_over_a_hidden_choice_posted_with_it(self):
        # The settings page posts every setting at once, the old hidden choice included.
        self.post_setting(True)
        self.post_hidden(True)
        self.post_setting(False)
        self.post_profile({"settings": {SETTING_KEY: True, self.KEY: True}})

        self.assertIs(self.access_props()["chatbot_hide_launcher"], False)

    def test_enabling_through_the_signup_flow_shows_the_button(self):
        self.post_setting(True)
        self.post_hidden(True)
        library_assistant.set_enabled(self.user, False)
        library_assistant.set_enabled(self.user, True)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], False)

    def test_saving_other_settings_keeps_the_button_hidden(self):
        self.post_setting(True)
        self.post_hidden(True)
        self.post_setting(True)

        self.assertIs(self.access_props()["chatbot_hide_launcher"], True)


class RequestedChatbotVersionTest(SimpleTestCase):
    def request(self, query="", session=None):
        from django.test import RequestFactory

        request = RequestFactory().get("/texts" + query)
        request.session = session or {}
        return request

    def test_first_visit_uses_the_query_param(self):
        from reader.views import requested_chatbot_version

        self.assertEqual(requested_chatbot_version(self.request("?chatbot_version=302")), "302")

    def test_later_visits_use_the_session(self):
        from reader.views import requested_chatbot_version

        self.assertEqual(requested_chatbot_version(self.request(session={"chatbot_version": "302"})), "302")

    def test_query_param_beats_the_session(self):
        from reader.views import requested_chatbot_version

        request = self.request("?chatbot_version=303", {"chatbot_version": "302"})
        self.assertEqual(requested_chatbot_version(request), "303")

    def test_clear_and_junk_mean_no_preview(self):
        from reader.views import requested_chatbot_version

        self.assertIsNone(requested_chatbot_version(self.request("?chatbot_version=clear")))
        self.assertIsNone(requested_chatbot_version(self.request("?chatbot_version=abc")))
        self.assertIsNone(requested_chatbot_version(self.request()))
