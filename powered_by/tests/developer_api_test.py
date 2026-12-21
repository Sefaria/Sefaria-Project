"""
The developer settings API: verification, profile, projects, keys and Powered by listings.
"""

import json
import re
import threading
import time
from datetime import timedelta
from unittest.mock import patch
from urllib.error import URLError

import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth.models import User
from django.core import mail
from django.db import connection, connections, transaction
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_recaptcha.client import RecaptchaResponse

from powered_by import developer, developer_views
from powered_by.models import ApiKey, ApiProject, ApiTier, Project, SubmissionSource
from reader.conftest import create_test_user, page_props, purge_test_profiles
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db

PROFILE = {"developerName": "Tova Levi", "description": "Daily study tools.", "termsAccepted": True}
PROJECT = {
    "name": "Daf Portal",
    "description": "A daily page companion.",
    "organization": "",
    "websiteUrl": "https://dafportal.org/app",
    "visibility": "private",
    "aiAssisted": True,
}

PUBLISH_ANSWERS = {
    "showName": True,
    "currentRole": "Teacher",
    "technicalLevel": "very",
    "categories": ["learning", "ai"],
    "sourceCode": "https://github.com/example/daf-portal",
    "tools": ["Sefaria API", "Sefaria MCP"],
    "otherTech": "React, Postgres",
    "inspiration": "My chavruta.",
    "monthlyUsers": "100",
    "anythingElse": "Thanks!",
    "addedLogo": True,
    "addedDonateLink": True,
}


def gallery_ids():
    return [p["id"] for p in json.loads(Client().get("/api/powered-by").content)["projects"]]


def make_api_project(user, **fields):
    """A settings-made profile with its live API project, owned by user."""
    profile = Project.objects.create(
        submission_source=SubmissionSource.DEVELOPER_SETTINGS,
        submission_date=timezone.now(),
        project_name="Race",
        **fields,
    )
    return ApiProject.objects.create(profile=profile, owner=user)


@override_settings(DEVELOPER_SETTINGS_ENABLED=True)
class DeveloperApiTestCase(TestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("devapi")
        purge_test_profiles(self.user)
        self.client.force_login(self.user)

    def tearDown(self):
        purge_test_profiles(self.user)

    def call(self, method, url, body=None, client=None):
        client = client or self.client
        data = json.dumps(body) if body is not None else ""
        response = getattr(client, method)("/api/developer/" + url, data, content_type="application/json")
        return response.status_code, json.loads(response.content)

    def verify_email(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=True)

    def set_up_developer(self):
        self.verify_email()
        self.call("post", "enable")
        status, state = self.call("post", "profile", {"profile": PROFILE})
        assert status == 200, state
        return state

    def create_project(self, **fields):
        status, state = self.call("post", "projects", {"project": {**PROJECT, **fields}})
        assert status == 200, state
        return next(p for p in state["projects"] if p["id"] == state["projectId"])

    def create_key(self, project_id, label="Production"):
        status, state = self.call("post", f"projects/{project_id}/keys", {"label": label})
        assert status == 200, state
        return state


class VerificationTest(DeveloperApiTestCase):
    def test_a_new_account_is_unverified_and_cannot_turn_developer_settings_on(self):
        status, state = self.call("get", "state")

        self.assertEqual(status, 200)
        self.assertFalse(state["emailVerified"])
        self.assertFalse(state["ssoConnected"])
        self.assertEqual(self.call("post", "enable")[0], 400)

    def test_a_verified_email_turns_developer_settings_on(self):
        self.verify_email()

        status, state = self.call("post", "enable")

        self.assertEqual(status, 200)
        self.assertTrue(state["developerEnabled"])

    def test_the_confirmation_email_has_an_html_version_with_the_same_link(self):
        self.call("post", "confirmation")

        message = mail.outbox[0]
        link = re.search(r"https?://\S+/settings/developer/confirm-email/\S+", message.body).group(0)
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn('href="%s"' % link, html)

    def test_the_confirmation_email_turns_off_mandrill_click_tracking(self):
        self.call("post", "confirmation")

        self.assertIs(mail.outbox[0].track_clicks, False)

    def test_the_emailed_link_confirms_the_address_without_a_login_and_turns_developer_settings_on(self):
        status, state = self.call("post", "confirmation")

        self.assertEqual(status, 200)
        self.assertIsNotNone(state["confirmationSentAt"])
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https?://\S+/settings/developer/confirm-email/\S+", mail.outbox[0].body).group(0)

        response = Client().get(link)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], "/settings/developer/email-confirmed")
        state = self.call("get", "state")[1]
        self.assertTrue(state["emailVerified"])
        self.assertTrue(state["developerEnabled"])
        self.assertIsNone(state["confirmationSentAt"])

    def test_a_second_email_within_a_minute_is_refused(self):
        self.call("post", "confirmation")

        response = self.client.post("/api/developer/confirmation", "", content_type="application/json")

        self.assertEqual(response.status_code, 429)
        self.assertTrue(0 < int(response["Retry-After"]) <= 60)
        self.assertIn("error", json.loads(response.content))
        self.assertEqual(len(mail.outbox), 1)

    def test_a_failed_send_is_not_shown_as_sent_but_still_throttles(self):
        failing_send = patch("powered_by.developer_views.send_confirmation_email", side_effect=RuntimeError("refused"))
        with failing_send, self.assertRaises(RuntimeError):
            developer_views.send_confirmation(None, self.user)

        self.assertIsNone(self.call("get", "state")[1]["confirmationSentAt"])
        self.assertEqual(self.call("post", "confirmation")[0], 429)

    def test_cancelling_does_not_reset_the_cooldown(self):
        self.call("post", "confirmation")
        self.call("delete", "confirmation")

        self.assertEqual(self.call("post", "confirmation")[0], 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_another_email_is_sent_after_the_cooldown(self):
        self.call("post", "confirmation")
        later = timezone.now() + timedelta(seconds=61)

        with patch("powered_by.developer.timezone.now", return_value=later):
            status, _ = self.call("post", "confirmation")

        self.assertEqual(status, 200)
        self.assertEqual(len(mail.outbox), 2)

    def test_a_bad_link_is_not_found(self):
        self.assertEqual(Client().get("/settings/developer/confirm-email/not-a-key").status_code, 404)

    def test_cancelling_stops_waiting_for_the_link(self):
        self.call("post", "confirmation")

        state = self.call("delete", "confirmation")[1]

        self.assertIsNone(state["confirmationSentAt"])

    def test_the_landing_page_needs_no_login(self):
        self.assertEqual(Client().get("/settings/developer/email-confirmed").status_code, 200)

    def test_projects_need_developer_settings_set_up(self):
        self.verify_email()

        self.assertEqual(self.call("post", "projects", {"project": PROJECT})[0], 403)

    def test_the_api_needs_a_login(self):
        self.assertEqual(self.call("get", "state", client=Client())[0], 401)


class SsoVerificationTest(DeveloperApiTestCase):
    """
    A Google or Apple login verifies the account only if the provider marked the account email verified.
    """

    def connect(self, provider, email=None, **claims):
        SocialAccount.objects.create(
            user=self.user,
            provider=provider,
            uid=provider + "-1",
            extra_data={"email": email or self.user.email, **claims},
        )

    def test_google_with_a_verified_email_verifies_the_account(self):
        self.connect("google", email_verified=True)

        state = self.call("get", "state")[1]

        self.assertTrue(state["ssoConnected"])
        self.assertEqual(self.call("post", "enable")[0], 200)

    def test_apple_with_a_verified_email_verifies_the_account(self):
        self.connect("apple", email_verified="true")

        self.assertTrue(self.call("get", "state")[1]["ssoConnected"])

    def test_google_with_an_unverified_email_gets_the_link_instead(self):
        self.connect("google", email_verified=False)

        self.assertFalse(self.call("get", "state")[1]["ssoConnected"])
        self.assertEqual(self.call("post", "enable")[0], 400)
        self.assertEqual(self.call("post", "confirmation")[0], 200)
        self.assertEqual(len(mail.outbox), 1)

    def test_apple_with_an_unverified_email_does_not_verify_the_account(self):
        self.connect("apple", email_verified="false")

        self.assertFalse(self.call("get", "state")[1]["ssoConnected"])

    def test_a_provider_verified_email_that_is_not_the_account_email_does_not_count(self):
        self.connect("google", email="someone.else@example.org", email_verified=True)

        self.assertFalse(self.call("get", "state")[1]["ssoConnected"])


class ConfirmationLinkTest(DeveloperApiTestCase):
    """
    Opening an emailed link: expired, already used, or for an address that is no longer the account email.
    """

    def link_key(self, age=timedelta(0)):
        sent = time.time() - age.total_seconds()
        with patch("django.core.signing.time.time", return_value=sent):
            return developer.confirmation_for(self.user).key

    def open_link(self, key):
        response = Client().get("/settings/developer/confirm-email/" + key)
        if response.status_code != 200:
            return response.status_code, None
        return 200, page_props(response.content.decode("utf-8"))["initialDeveloperEmailLink"]

    def new_link(self, key):
        response = Client().post(
            "/api/developer/confirmation/new-link", json.dumps({"key": key}), content_type="application/json"
        )
        return response.status_code

    def test_an_expired_link_offers_a_new_one_and_confirms_nothing(self):
        key = self.link_key(age=timedelta(days=3, minutes=1))

        status, link = self.open_link(key)

        self.assertEqual(status, 200)
        self.assertEqual(link, {"status": "expired", "key": key, "account": self.user.id})
        self.assertFalse(self.call("get", "state")[1]["emailVerified"])

    def test_the_confirmed_page_names_the_links_account_once_for_analytics(self):
        client = Client()  # no login: the link may be opened anywhere
        self.assertEqual(client.get("/settings/developer/confirm-email/" + self.link_key()).status_code, 302)

        first = page_props(client.get("/settings/developer/email-confirmed").content.decode("utf-8"))
        again = page_props(client.get("/settings/developer/email-confirmed").content.decode("utf-8"))

        self.assertEqual(first["initialDeveloperEmailLink"], {"status": "confirmed", "account": self.user.id})
        self.assertEqual(again["initialDeveloperEmailLink"], {"status": "confirmed", "account": None})

    def test_a_new_link_for_an_expired_one_is_emailed_without_a_login_and_works(self):
        key = self.link_key(age=timedelta(days=4))

        self.assertEqual(self.new_link(key), 200)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.user.email])
        link = re.search(r"https?://\S+/settings/developer/confirm-email/\S+", mail.outbox[0].body).group(0)
        self.assertEqual(Client().get(link).status_code, 302)
        self.assertTrue(self.call("get", "state")[1]["emailVerified"])

    def test_a_new_link_request_with_a_key_that_is_not_text_is_a_400_not_a_500(self):
        for key in (123, ["a"], {"a": 1}, True, 1.5):
            response = Client().post(
                "/api/developer/confirmation/new-link", {"key": key}, content_type="application/json"
            )

            self.assertEqual(response.status_code, 400, key)
            self.assertIn("error", json.loads(response.content))
        self.assertEqual(len(mail.outbox), 0)

    def test_new_links_share_the_resend_limits(self):
        key = self.link_key(age=timedelta(days=4))

        self.assertEqual(self.new_link(key), 200)
        self.assertEqual(self.new_link(key), 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_used_link_shows_already_confirmed(self):
        key = self.link_key()
        self.assertEqual(self.open_link(key)[0], 302)

        status, link = self.open_link(key)

        self.assertEqual(status, 200)
        self.assertEqual(link["status"], "already-confirmed")
        self.assertEqual(self.new_link(key), 404)

    def test_a_link_for_an_address_that_is_no_longer_the_account_email_is_rejected(self):
        key = self.link_key()
        old_email = self.user.email
        self.user.email = "tova.new@example.org"
        self.user.save()

        status, link = self.open_link(key)

        self.assertEqual(status, 200)
        self.assertEqual(link["status"], "not-account-email")
        self.assertFalse(EmailAddress.objects.filter(email__iexact=old_email, verified=True).exists())
        self.assertEqual(self.new_link(key), 404)
        self.assertEqual(len(mail.outbox), 0)

    def test_changing_the_account_email_removes_the_old_address(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=True)
        old_email = self.user.email

        self.user.email = "tova.new@example.org"
        self.user.save()

        self.assertFalse(EmailAddress.objects.filter(user=self.user, email__iexact=old_email).exists())

    def test_saving_the_account_without_changing_its_email_keeps_the_address(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=True)

        self.user.first_name = "Tova"
        self.user.save()
        self.user.save(update_fields=["last_login"])

        self.assertTrue(EmailAddress.objects.get(user=self.user).verified)

    def test_a_link_we_did_not_sign_is_not_found(self):
        self.assertEqual(self.open_link("not-a-key")[0], 404)
        self.assertEqual(self.new_link("not-a-key"), 404)


class ResendLimitTest(DeveloperApiTestCase):
    """
    About one confirmation email a minute and five a day.
    """

    def send_at(self, when):
        with patch("powered_by.developer.timezone.now", return_value=when):
            response = self.client.post("/api/developer/confirmation", "", content_type="application/json")
        return response

    def test_a_sixth_email_in_a_day_is_refused_until_the_first_is_a_day_old(self):
        start = timezone.now()
        for i in range(5):
            self.assertEqual(self.send_at(start + timedelta(minutes=2 * i)).status_code, 200)

        refused = self.send_at(start + timedelta(hours=1))

        self.assertEqual(refused.status_code, 429)
        self.assertIn("5 links today", json.loads(refused.content)["error"])
        self.assertEqual(int(refused["Retry-After"]), 23 * 60 * 60 + 1)
        self.assertEqual(self.send_at(start + timedelta(days=1, seconds=1)).status_code, 200)
        self.assertEqual(len(mail.outbox), 6)


class ThrottleStorageTest(DeveloperApiTestCase):
    """The limits live outside the profile settings, so a whole-profile save cannot reset them."""

    def send(self):
        return self.client.post("/api/developer/confirmation", "", content_type="application/json").status_code

    def test_a_stale_profile_save_cannot_erase_the_cooldown(self):
        stale = UserProfile(id=self.user.id)
        self.assertEqual(self.send(), 200)

        stale.save()

        self.assertEqual(self.send(), 429)
        self.assertEqual(len(mail.outbox), 1)

    def test_a_stale_profile_save_cannot_erase_the_daily_limit(self):
        start = timezone.now()
        stale = UserProfile(id=self.user.id)
        for i in range(5):
            with patch("powered_by.developer.timezone.now", return_value=start + timedelta(minutes=2 * i)):
                self.assertEqual(self.send(), 200)

        stale.save()

        with patch("powered_by.developer.timezone.now", return_value=start + timedelta(minutes=30)):
            self.assertEqual(self.send(), 429)

    def test_sends_an_older_version_recorded_in_the_profile_still_count(self):
        start = timezone.now() - timedelta(hours=2)
        profile = UserProfile(id=self.user.id)
        profile.settings[developer.CONFIRMATION_SENDS_SETTING] = [
            developer.iso(start + timedelta(minutes=2 * i)) for i in range(5)
        ]
        profile.save()

        self.assertEqual(self.send(), 429)

    def test_a_send_is_stored_in_the_throttle_collection_and_not_in_the_profile(self):
        self.assertEqual(self.send(), 200)

        self.assertEqual(len(db.developer_confirmation_throttle.find_one({"uid": self.user.id})["sends"]), 1)
        self.assertNotIn(developer.CONFIRMATION_SENDS_SETTING, UserProfile(id=self.user.id).settings)


class EmailChangeTest(DeveloperApiTestCase):
    """
    Changing the account email resets verification: existing keys keep working and stay manageable,
    but no new project or key until the new address is confirmed.
    """

    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.project = self.create_project()
        state = self.create_key(self.project["id"])
        self.key_id = state["keyId"]
        self.user.email = "tova.new@example.org"
        self.user.username = self.user.email
        self.user.save()

    def test_the_account_is_no_longer_verified_but_keeps_its_projects_and_keys(self):
        state = self.call("get", "state")[1]

        self.assertFalse(state["emailVerified"])
        self.assertTrue(state["developerEnabled"])
        self.assertEqual([p["id"] for p in state["projects"]], [self.project["id"]])
        self.assertEqual(len(state["projects"][0]["keys"]), 1)
        self.assertIsNone(ApiKey.objects.get(id=self.key_id).revoked_at)

    def test_new_projects_and_keys_are_blocked(self):
        self.assertEqual(self.call("post", "projects", {"project": PROJECT})[0], 403)
        self.assertEqual(self.call("post", "projects/{}/keys".format(self.project["id"]), {"label": "Two"})[0], 403)

    def test_existing_projects_and_keys_can_still_be_managed(self):
        self.assertEqual(
            self.call("post", "projects/" + self.project["id"], {"project": {**PROJECT, "name": "Renamed"}})[0], 200
        )
        self.assertEqual(self.call("post", "profile", {"profile": PROFILE})[0], 200)
        self.assertEqual(self.call("delete", "keys/" + self.key_id)[0], 200)
        self.assertIsNotNone(ApiKey.objects.get(id=self.key_id).revoked_at)

    def test_submitting_an_existing_project_to_powered_by_is_blocked(self):
        body = {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}}
        status, response = self.call("post", "projects/" + self.project["id"], body)

        self.assertEqual(status, 403)
        self.assertIn("Powered by", response["error"])
        self.assertFalse(ApiProject.objects.get(id=int(self.project["id"])).profile.show_name)

    def test_making_a_private_project_public_without_powered_by_answers_is_blocked(self):
        body = {"project": {**PROJECT, "visibility": "public"}}
        status, response = self.call("post", "projects/" + self.project["id"], body)

        self.assertEqual(status, 403)
        self.assertIn("Powered by", response["error"])
        self.assertTrue(ApiProject.objects.get(id=int(self.project["id"])).profile.request_not_to_publish)

    def test_a_project_already_public_can_still_be_edited(self):
        profile = ApiProject.objects.get(id=int(self.project["id"])).profile
        profile.request_not_to_publish = False
        profile.save()
        body = {"project": {**PROJECT, "name": "Renamed", "visibility": "public"}}

        self.assertEqual(self.call("post", "projects/" + self.project["id"], body)[0], 200)
        self.assertFalse(ApiProject.objects.get(id=int(self.project["id"])).profile.request_not_to_publish)

    def test_a_link_sent_to_the_old_address_is_not_pending_for_the_new_one(self):
        self.user.email = "tova.old@example.org"
        self.user.save()
        self.call("post", "confirmation")
        self.user.email = "tova.new@example.org"
        self.user.save()

        self.assertIsNone(self.call("get", "state")[1]["confirmationSentAt"])

    def test_confirming_the_new_address_unblocks_new_projects(self):
        status, state = self.call("post", "confirmation")
        self.assertEqual(status, 200)
        self.assertIsNotNone(state["confirmationSentAt"])
        link = re.search(r"https?://\S+/settings/developer/confirm-email/\S+", mail.outbox[0].body).group(0)

        self.assertEqual(Client().get(link).status_code, 302)

        self.assertTrue(self.call("get", "state")[1]["emailVerified"])
        self.create_project(name="Second")


class ProfileTest(DeveloperApiTestCase):
    def test_the_profile_is_saved_with_the_terms_accepted(self):
        state = self.set_up_developer()

        self.assertEqual(state["profile"]["developerName"], "Tova Levi")
        self.assertTrue(state["profile"]["termsAccepted"])

    def test_the_terms_must_be_accepted(self):
        self.verify_email()

        status, _ = self.call("post", "profile", {"profile": {**PROFILE, "termsAccepted": False}})

        self.assertEqual(status, 400)

    def test_each_technical_level_reads_back_as_picked(self):
        self.set_up_developer()
        for level in ("very", "somewhat", "not"):
            with self.subTest(level=level):
                status, state = self.call("post", "profile", {"profile": {**PROFILE, "technicalLevel": level}})

                self.assertEqual(status, 200, state)
                self.assertEqual(state["profile"]["technicalLevel"], level)
                _, state = self.call("get", "state")
                self.assertEqual(state["profile"]["technicalLevel"], level)

    def test_a_technical_level_off_the_list_is_refused(self):
        self.verify_email()

        status, _ = self.call("post", "profile", {"profile": {**PROFILE, "technicalLevel": "expert"}})

        self.assertEqual(status, 400)

    def test_a_profile_save_without_a_technical_level_keeps_the_stored_answer(self):
        self.set_up_developer()
        self.call("post", "profile", {"profile": {**PROFILE, "technicalLevel": "not"}})
        legacy = {k: v for k, v in PROFILE.items() if k != "technicalLevel"}

        status, state = self.call("post", "profile", {"profile": {**legacy, "notADeveloper": False}})

        self.assertEqual(status, 200, state)
        self.assertEqual(self.call("get", "state")[1]["profile"]["technicalLevel"], "not")

    def test_a_first_profile_save_without_a_technical_level_reads_not_a_developer(self):
        self.verify_email()
        legacy = {k: v for k, v in PROFILE.items() if k != "technicalLevel"}

        status, state = self.call("post", "profile", {"profile": {**legacy, "notADeveloper": True}})

        self.assertEqual(status, 200, state)
        self.assertEqual(state["profile"]["technicalLevel"], "somewhat")

    def test_a_profile_stored_as_yes_or_no_reads_as_a_technical_level(self):
        self.set_up_developer()
        for not_a_developer, level in ((False, "very"), (True, "somewhat")):
            with self.subTest(not_a_developer=not_a_developer):
                profile = UserProfile(id=self.user.id)
                stored = {**PROFILE, "notADeveloper": not_a_developer}
                profile.settings[developer.PROFILE_SETTING] = stored
                profile.save()

                _, state = self.call("get", "state")

                self.assertEqual(state["profile"]["technicalLevel"], level)
                self.assertNotIn("notADeveloper", state["profile"])


class ProjectTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()

    def test_a_project_is_a_powered_by_row_owned_by_the_account(self):
        project = self.create_project()

        api_project = ApiProject.objects.get(id=int(project["id"]))
        row = api_project.profile
        self.assertEqual(api_project.owner, self.user)
        self.assertEqual(row.submission_source, SubmissionSource.DEVELOPER_SETTINGS)
        self.assertEqual(api_project.tier_id, "developer")
        self.assertTrue(row.request_not_to_publish)
        self.assertEqual(project["visibility"], "private")
        self.assertFalse(project["linkedListing"])

    def test_a_public_project_is_listed_and_a_private_one_is_not(self):
        public = ApiProject.objects.get(id=int(self.create_project(visibility="public")["id"])).profile
        private = ApiProject.objects.get(id=int(self.create_project(visibility="private")["id"])).profile

        self.assertFalse(public.request_not_to_publish)
        self.assertTrue(private.request_not_to_publish)
        self.assertTrue(public.is_published)
        self.assertFalse(private.is_published, "a project its owner keeps private is never published")
        listed = gallery_ids()
        self.assertIn(public.id, listed)
        self.assertNotIn(private.id, listed)

    def test_a_project_needs_a_name_and_a_visibility_and_a_valid_website(self):
        for fields in ({"name": ""}, {"visibility": None}, {"websiteUrl": "not a site"}):
            status, _ = self.call("post", "projects", {"project": {**PROJECT, **fields}})
            self.assertEqual(status, 400, fields)

    def test_making_a_public_project_private_withdraws_consent_and_unlists_it(self):
        project = self.create_project(visibility="public")

        status, state = self.call(
            "post", "projects/" + project["id"], {"project": {**PROJECT, "visibility": "private"}}
        )

        self.assertEqual(status, 200)
        row = ApiProject.objects.get(id=int(project["id"])).profile
        self.assertTrue(row.request_not_to_publish)
        self.assertFalse(row.is_published, "going private unpublishes; staff republish if it goes public again")
        self.assertNotIn(row.id, gallery_ids())
        self.assertIsNotNone(state["projects"][0]["consentWithdrawnAt"])

    def publish(self, project_id):
        body = {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}}
        status, state = self.call("post", "projects/" + project_id, body)
        self.assertEqual(status, 200, state)
        return ApiProject.objects.get(id=int(project_id)).profile

    def set_visibility(self, project_id, visibility):
        status, state = self.call("post", "projects/" + project_id, {"project": {**PROJECT, "visibility": visibility}})
        self.assertEqual(status, 200, state)

    def test_publishing_a_project_private_since_it_was_made_lists_it(self):
        project = self.create_project(visibility="private")

        row = self.publish(project["id"])

        self.assertFalse(row.request_not_to_publish)
        self.assertTrue(row.is_published)
        self.assertIn(row.id, gallery_ids())

    def test_a_project_whose_owner_withdrew_consent_stays_unlisted_when_public_again(self):
        project = self.create_project(visibility="public")
        self.set_visibility(project["id"], "private")

        row = self.publish(project["id"])

        self.assertFalse(row.request_not_to_publish)
        self.assertFalse(row.is_published, "staff publish it again")
        self.assertNotIn(row.id, gallery_ids())

    def test_a_project_staff_took_down_stays_unlisted_however_its_owner_toggles_it(self):
        project = self.create_project(visibility="public")
        profile = ApiProject.objects.get(id=int(project["id"])).profile
        profile.is_published = False
        profile.save()

        self.set_visibility(project["id"], "public")
        self.assertFalse(Project.objects.get(id=profile.id).is_published)
        self.set_visibility(project["id"], "private")
        row = self.publish(project["id"])

        self.assertFalse(row.is_published)
        self.assertNotIn(row.id, gallery_ids())

    def test_a_linked_listing_marked_not_to_publish_stays_unlisted_when_made_public(self):
        listing = Project.objects.create(
            submission_source=SubmissionSource.FORMSTACK,
            project_name="Tehillim Circle",
            project_link="https://tehillimcircle.org",
            request_not_to_publish=True,
        )
        claimed = str(ApiProject.objects.create(profile=listing, owner=self.user).id)

        row = self.publish(claimed)

        self.assertFalse(row.request_not_to_publish)
        self.assertFalse(row.is_published, "staff may have unpublished it; only they can tell")
        self.assertNotIn(row.id, gallery_ids())

    def test_deleting_a_project_revokes_its_keys_and_keeps_the_rows(self):
        project = self.create_project()
        self.create_key(project["id"])

        status, state = self.call("delete", "projects/" + project["id"])

        self.assertEqual(status, 200)
        self.assertEqual(state["projects"], [])
        self.assertIsNotNone(ApiProject.objects.get(id=int(project["id"])).deleted_at)
        self.assertTrue(all(k.revoked_at for k in ApiKey.objects.filter(project_id=int(project["id"]))))

    def test_another_account_cannot_see_or_change_the_project(self):
        project = self.create_project()
        other = create_test_user("devapiother")
        client = Client()
        client.force_login(other)
        try:
            self.assertEqual(self.call("get", "state", client=client)[1]["projects"], [])
            EmailAddress.objects.create(user=other, email=other.email, primary=True, verified=True)
            self.call("post", "enable", client=client)
            self.call("post", "profile", {"profile": PROFILE}, client=client)
            self.assertEqual(self.call("delete", "projects/" + project["id"], client=client)[0], 404)
        finally:
            purge_test_profiles(other)


class PurposeTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()

    def row(self, project):
        return ApiProject.objects.get(id=int(project["id"])).profile

    def edit(self, project, **fields):
        return self.call("post", "projects/" + project["id"], {"project": {**PROJECT, **fields}})

    def test_a_create_saves_the_purpose_and_the_state_returns_it(self):
        project = self.create_project(purpose="school")

        self.assertEqual(self.row(project).purpose, "school")
        self.assertEqual(project["purpose"], "school")
        _, state = self.call("get", "state")
        self.assertEqual(state["projects"][0]["purpose"], "school")

    def test_a_create_without_a_purpose_leaves_it_unset(self):
        project = self.create_project()

        self.assertIsNone(self.row(project).purpose)
        self.assertIsNone(project["purpose"])

    def test_an_edit_changes_the_purpose(self):
        project = self.create_project(purpose="school")

        status, state = self.edit(project, purpose="research")

        self.assertEqual(status, 200, state)
        self.assertEqual(self.row(project).purpose, "research")
        self.assertEqual(state["projects"][0]["purpose"], "research")

    def test_an_edit_without_a_purpose_keeps_the_stored_one(self):
        project = self.create_project(purpose="community")

        for fields in ({}, {"purpose": ""}, {"purpose": None}):
            status, _ = self.edit(project, name="Renamed", **fields)
            self.assertEqual(status, 200, fields)
            self.assertEqual(self.row(project).purpose, "community", fields)

    def test_a_publish_submit_keeps_the_purpose(self):
        project = self.create_project(purpose="commercial")

        status, _ = self.edit(project, visibility="public", poweredBy=PUBLISH_ANSWERS)

        self.assertEqual(status, 200)
        self.assertEqual(self.row(project).purpose, "commercial")

    def test_a_purpose_not_on_the_form_is_refused(self):
        for purpose in ("hobby", "Personal", ["personal"], 1):
            status, _ = self.call("post", "projects", {"project": {**PROJECT, "purpose": purpose}})
            self.assertEqual(status, 400, purpose)
        project = self.create_project(purpose="personal")
        status, _ = self.edit(project, purpose="hobby")
        self.assertEqual(status, 400)
        self.assertEqual(self.row(project).purpose, "personal")


class PublishAnswersTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.project = self.create_project()

    def submit(self, answers, **fields):
        body = {"project": {**PROJECT, "visibility": "public", **fields, "poweredBy": answers}}
        return self.call("post", "projects/" + self.project["id"], body)

    def row(self):
        return ApiProject.objects.get(id=int(self.project["id"])).profile

    def test_a_new_project_has_no_answers_and_its_name_is_not_shown(self):
        row = self.row()
        self.assertFalse(row.show_name)
        self.assertFalse(row.has_donate_link)
        self.assertEqual(self.project["poweredBy"]["categories"], [])

    def test_submitting_stores_every_answer_on_the_powered_by_row(self):
        status, state = self.submit(PUBLISH_ANSWERS)

        self.assertEqual(status, 200, state)
        row = self.row()
        self.assertTrue(row.show_name)
        self.assertEqual(row.job_title, "Teacher")
        self.assertTrue(row.is_developer)
        self.assertEqual(row.project_category, "learning,ai")
        self.assertEqual(row.project_source_code, "https://github.com/example/daf-portal")
        self.assertEqual(row.sefaria_tools_used, ["Sefaria API", "Sefaria MCP"])
        self.assertEqual(row.tech_used_raw, "React, Postgres")
        self.assertEqual(row.project_why, "My chavruta.")
        self.assertEqual(row.project_reach, "100")
        self.assertEqual(row.anything_else, "Thanks!")
        self.assertTrue(row.has_pbs_logo)
        self.assertTrue(row.has_donate_link)
        self.assertTrue(row.vibe_coded)

    def test_each_technical_level_is_stored_and_sets_is_developer_only_for_very(self):
        for level, is_developer in (("very", True), ("somewhat", False), ("not", False)):
            with self.subTest(level=level):
                status, state = self.submit({**PUBLISH_ANSWERS, "technicalLevel": level})

                self.assertEqual(status, 200, state)
                row = self.row()
                self.assertEqual(row.technical_level, level)
                self.assertEqual(row.is_developer, is_developer)
                self.assertEqual(state["projects"][0]["poweredBy"]["technicalLevel"], level)

    def test_a_save_without_a_technical_level_keeps_the_stored_answer(self):
        self.submit(PUBLISH_ANSWERS)
        legacy = {k: v for k, v in PUBLISH_ANSWERS.items() if k != "technicalLevel"}

        status, state = self.submit({**legacy, "isDeveloper": False})

        self.assertEqual(status, 200, state)
        row = self.row()
        self.assertEqual(row.technical_level, "very")
        self.assertTrue(row.is_developer)

    def test_a_publish_technical_level_off_the_list_is_refused(self):
        status, _ = self.submit({**PUBLISH_ANSWERS, "technicalLevel": "expert"})

        self.assertEqual(status, 400)

    def test_the_answers_come_back_in_the_state(self):
        _, state = self.submit(PUBLISH_ANSWERS)

        self.assertEqual(state["projects"][0]["poweredBy"], PUBLISH_ANSWERS)

    def test_a_create_can_carry_the_answers(self):
        project = self.create_project(visibility="public", poweredBy=PUBLISH_ANSWERS)

        self.assertEqual(project["poweredBy"], PUBLISH_ANSWERS)

    def test_an_edit_without_answers_keeps_the_stored_ones(self):
        self.submit(PUBLISH_ANSWERS)

        status, _ = self.call("post", "projects/" + self.project["id"], {"project": {**PROJECT, "name": "Renamed"}})

        self.assertEqual(status, 200)
        row = self.row()
        self.assertEqual(row.project_name, "Renamed")
        self.assertEqual(row.job_title, "Teacher")
        self.assertTrue(row.has_donate_link)

    def test_a_resubmit_clears_answers_left_empty(self):
        self.submit(PUBLISH_ANSWERS)

        self.submit({"categories": ["other"]})

        row = self.row()
        self.assertFalse(row.show_name)
        self.assertEqual(row.job_title, "")
        self.assertIsNone(row.project_source_code)
        self.assertEqual(row.sefaria_tools_used, [])
        self.assertEqual(row.anything_else, "")
        self.assertFalse(row.has_donate_link)

    def test_the_answers_leave_staff_notes_alone_and_never_show_them(self):
        row = self.row()
        row.notes = "Staff only: follow up about the logo."
        row.save()

        _, state = self.submit(PUBLISH_ANSWERS)

        self.assertEqual(self.row().notes, "Staff only: follow up about the logo.")
        self.assertEqual(state["projects"][0]["poweredBy"]["anythingElse"], "Thanks!")
        self.assertNotIn("Staff only", json.dumps(state))
        _, state = self.call("get", "state")
        self.assertNotIn("Staff only", json.dumps(state))

        self.submit({"categories": ["other"]})

        self.assertEqual(self.row().notes, "Staff only: follow up about the logo.")

    def test_bad_answers_are_refused_and_nothing_is_saved(self):
        for answers in (
            {**PUBLISH_ANSWERS, "categories": []},
            {**PUBLISH_ANSWERS, "categories": ["Learning & Study Tools"]},
            {**PUBLISH_ANSWERS, "tools": "Sefaria API"},
            {**PUBLISH_ANSWERS, "sourceCode": "not a link"},
            {**PUBLISH_ANSWERS, "currentRole": "x" * 256},
            {**PUBLISH_ANSWERS, "anythingElse": "x" * 2001},
            "not an object",
        ):
            status, _ = self.submit(answers)
            self.assertEqual(status, 400, answers)
        self.assertEqual(self.row().job_title, "")

    def test_the_gallery_does_not_show_whether_the_name_may_be_shown(self):
        project = self.create_project(visibility="public", poweredBy=PUBLISH_ANSWERS)

        listings = json.loads(Client().get("/api/powered-by").content)["projects"]
        listing = next(p for p in listings if p["id"] == ApiProject.objects.get(id=int(project["id"])).profile_id)

        self.assertNotIn("show_name", listing)
        self.assertNotIn("has_donate_link", listing)
        self.assertNotIn("anything_else", listing)
        self.assertNotIn("purpose", listing)


class _CaptchaCheck:
    """What powered_by.developer's reCAPTCHA client is asked, and its answer."""

    def __init__(self, valid=True, error=None):
        self.valid = valid
        self.error = error
        self.calls = []

    def __call__(self, recaptcha_response, private_key, remoteip):
        self.calls.append({"token": recaptcha_response, "secret": private_key, "ip": remoteip})
        if self.error:
            raise self.error
        return RecaptchaResponse(is_valid=self.valid, error_codes=[] if self.valid else ["invalid-input-response"])


@override_settings(RECAPTCHA_PUBLIC_KEY="site-key", RECAPTCHA_PRIVATE_KEY="secret-key")
class PublishCaptchaTest(DeveloperApiTestCase):
    """sc-49732: the publish form submits to Powered by only with a reCAPTCHA token Google accepts."""

    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.project = self.create_project(visibility="private")

    def check(self, **kwargs):
        checker = _CaptchaCheck(**kwargs)
        return checker, patch("powered_by.developer.recaptcha_client.submit", side_effect=checker)

    def publish(self, captcha=None, url=None):
        body = {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}}
        if captcha is not None:
            body["captcha"] = captcha
        return self.call("post", url or "projects/" + self.project["id"], body)

    def row(self, project_id=None):
        return ApiProject.objects.get(id=int(project_id or self.project["id"])).profile

    def test_a_submission_with_an_accepted_token_is_published(self):
        checker, patched = self.check()
        with patched:
            status, state = self.publish("good-token")

        self.assertEqual(status, 200, state)
        self.assertEqual(checker.calls, [{"token": "good-token", "secret": "secret-key", "ip": "127.0.0.1"}])
        self.assertFalse(self.row().request_not_to_publish)
        self.assertTrue(self.row().show_name)

    def test_a_submission_without_a_token_is_refused_without_asking_google(self):
        for captcha in (None, "", 42):
            with self.subTest(captcha=captcha):
                checker, patched = self.check()
                with patched:
                    status, response = self.publish(captcha)

                self.assertEqual(status, 400)
                self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
                self.assertEqual(checker.calls, [])
                self.assertTrue(self.row().request_not_to_publish)

    def test_a_token_google_rejects_is_refused_and_nothing_is_saved(self):
        _, patched = self.check(valid=False)
        with patched:
            status, response = self.publish("used-token")

        self.assertEqual(status, 400)
        self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
        self.assertTrue(self.row().request_not_to_publish)
        self.assertFalse(self.row().show_name)
        self.assertEqual(mail.outbox, [])

    def test_a_check_that_cannot_reach_google_is_refused(self):
        _, patched = self.check(error=URLError("timed out"))
        with patched:
            status, response = self.publish("good-token")

        self.assertEqual(status, 400)
        self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
        self.assertTrue(self.row().request_not_to_publish)

    def test_creating_and_submitting_a_new_project_needs_the_captcha_too(self):
        _, patched = self.check(valid=False)
        with patched:
            status, response = self.publish("bad", url="projects")

        self.assertEqual(status, 400)
        self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
        self.assertEqual(ApiProject.objects.filter(owner=self.user).count(), 1)

        checker, patched = self.check()
        with patched:
            status, state = self.publish("good", url="projects")

        self.assertEqual(status, 200, state)
        self.assertEqual(len(checker.calls), 1)
        self.assertFalse(self.row(state["projectId"]).request_not_to_publish)

    def test_saves_that_do_not_submit_to_powered_by_need_no_captcha(self):
        checker, patched = self.check(valid=False)
        with patched:
            created = self.create_project(visibility="private")
            status, state = self.call(
                "post",
                "projects/" + created["id"],
                {"project": {**PROJECT, "name": "Renamed", "visibility": "private"}},
            )

        self.assertEqual(status, 200, state)
        self.assertEqual(checker.calls, [])

    def test_making_a_private_project_public_without_answers_needs_the_captcha(self):
        body = {"project": {**PROJECT, "visibility": "public"}}
        checker, patched = self.check()
        with patched:
            status, response = self.call("post", "projects/" + self.project["id"], body)

        self.assertEqual(status, 400)
        self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
        self.assertEqual(checker.calls, [])
        self.assertTrue(self.row().request_not_to_publish)
        self.assertEqual(mail.outbox, [])

        with patched:
            status, state = self.call("post", "projects/" + self.project["id"], {**body, "captcha": "good"})

        self.assertEqual(status, 200, state)
        self.assertEqual(len(checker.calls), 1)
        self.assertFalse(self.row().request_not_to_publish)

    def test_creating_a_public_project_without_answers_needs_the_captcha(self):
        checker, patched = self.check()
        with patched:
            status, response = self.call("post", "projects", {"project": {**PROJECT, "visibility": "public"}})

        self.assertEqual(status, 400)
        self.assertEqual(response["error"], developer.CAPTCHA_FAILED_MESSAGE)
        self.assertEqual(ApiProject.objects.filter(owner=self.user).count(), 1)
        self.assertEqual(checker.calls, [])

    def test_editing_a_project_that_is_already_public_needs_no_captcha(self):
        profile = self.row()
        profile.request_not_to_publish = False
        profile.save()
        checker, patched = self.check(valid=False)
        with patched:
            status, state = self.call(
                "post",
                "projects/" + self.project["id"],
                {"project": {**PROJECT, "name": "Renamed", "visibility": "public"}},
            )

        self.assertEqual(status, 200, state)
        self.assertEqual(checker.calls, [])

    def test_google_is_given_the_connection_address_not_a_forwarded_one(self):
        checker, patched = self.check()
        with patched:
            body = {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}, "captcha": "t"}
            response = self.client.post(
                "/api/developer/projects/" + self.project["id"],
                json.dumps(body),
                content_type="application/json",
                HTTP_X_FORWARDED_FOR="203.0.113.9",
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(checker.calls[0]["ip"], "127.0.0.1")

    @override_settings(DEBUG=False)
    def test_no_captcha_is_asked_for_where_no_site_key_is_set(self):
        from django.conf import settings

        del settings.RECAPTCHA_PUBLIC_KEY
        checker, patched = self.check(valid=False)
        with patched:
            status, state = self.publish()

        self.assertEqual(status, 200, state)
        self.assertEqual(checker.calls, [])


class KeyTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.project = self.create_project()

    def test_a_new_key_is_a_random_unrestricted_registry_key(self):
        state = self.create_key(self.project["id"])

        api_key = ApiKey.objects.get(id=state["keyId"])
        self.assertRegex(api_key.key, r"^sfr_[A-Za-z0-9]{32}$")
        self.assertEqual(api_key.allowed_origins, [])
        self.assertEqual(state["keyValue"], api_key.key)
        self.assertEqual(state["projects"][0]["keys"][0]["prefix"], api_key.key[:10])
        self.assertNotIn(api_key.key, json.dumps(state["projects"]))

    def test_a_project_has_at_most_five_active_keys(self):
        for i in range(5):
            self.create_key(self.project["id"], f"Key {i}")

        status, _ = self.call("post", "projects/{}/keys".format(self.project["id"]), {"label": "One more"})

        self.assertEqual(status, 400)

    def test_restricting_a_key_allows_only_the_project_website_origin(self):
        key_id = self.create_key(self.project["id"])["keyId"]

        status, state = self.call("post", "keys/" + key_id, {"restrictToWebsite": True})

        self.assertEqual(status, 200)
        self.assertEqual(ApiKey.objects.get(id=key_id).allowed_origins, ["dafportal.org"])
        self.assertTrue(state["projects"][0]["keys"][0]["restrictToWebsite"])

    def test_a_new_website_moves_restricted_keys(self):
        restricted = self.create_key(self.project["id"], "Production")["keyId"]
        unrestricted = self.create_key(self.project["id"], "Local")["keyId"]
        self.call("post", "keys/" + restricted, {"restrictToWebsite": True})

        self.call(
            "post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": "https://new.example.org"}}
        )

        self.assertEqual(ApiKey.objects.get(id=restricted).allowed_origins, ["new.example.org"])
        self.assertEqual(ApiKey.objects.get(id=unrestricted).allowed_origins, [])

    def test_a_restricted_key_saves_the_domain_without_www(self):
        self.call(
            "post",
            "projects/" + self.project["id"],
            {"project": {**PROJECT, "websiteUrl": "https://www.Example.org/app"}},
        )
        key_id = self.create_key(self.project["id"])["keyId"]

        status, _ = self.call("post", "keys/" + key_id, {"restrictToWebsite": True})

        self.assertEqual(status, 200)
        self.assertEqual(ApiKey.objects.get(id=key_id).allowed_origins, ["example.org"])

    def test_a_key_cannot_be_restricted_to_a_shared_hosting_domain(self):
        self.call(
            "post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": "https://vercel.app"}}
        )
        key_id = self.create_key(self.project["id"])["keyId"]

        status, state = self.call("post", "keys/" + key_id, {"restrictToWebsite": True})

        self.assertEqual(status, 400)
        self.assertEqual(state["error"], developer.SHARED_DOMAIN_ERROR.format(domain="vercel.app"))
        self.assertEqual(ApiKey.objects.get(id=key_id).allowed_origins, [])

    def test_a_key_can_be_restricted_to_a_site_on_a_shared_host(self):
        self.call(
            "post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": "https://myapp.vercel.app"}}
        )
        key_id = self.create_key(self.project["id"])["keyId"]

        status, _ = self.call("post", "keys/" + key_id, {"restrictToWebsite": True})

        self.assertEqual(status, 200)
        self.assertEqual(ApiKey.objects.get(id=key_id).allowed_origins, ["myapp.vercel.app"])

    def test_the_website_cannot_move_to_a_shared_hosting_domain_while_a_key_is_restricted(self):
        restricted = self.create_key(self.project["id"], "Production")["keyId"]
        self.call("post", "keys/" + restricted, {"restrictToWebsite": True})

        status, state = self.call(
            "post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": "https://github.io"}}
        )

        self.assertEqual(status, 400)
        self.assertEqual(state["error"], developer.SHARED_DOMAIN_ERROR.format(domain="github.io"))
        self.assertEqual(ApiProject.objects.get(id=int(self.project["id"])).profile.project_link, PROJECT["websiteUrl"])
        self.assertEqual(ApiKey.objects.get(id=restricted).allowed_origins, ["dafportal.org"])

    def test_removing_the_website_turns_off_its_keys_limits_in_the_same_save(self):
        restricted = self.create_key(self.project["id"], "Production")["keyId"]
        unrestricted = self.create_key(self.project["id"], "Local")["keyId"]
        self.call("post", "keys/" + restricted, {"restrictToWebsite": True})
        url = "projects/" + self.project["id"]

        status, state = self.call("post", url, {"project": {**PROJECT, "name": "Renamed", "websiteUrl": ""}})

        self.assertEqual(status, 200, state)
        project = ApiProject.objects.get(id=int(self.project["id"])).profile
        self.assertEqual((project.project_name, project.project_link), ("Renamed", ""))
        self.assertEqual(ApiKey.objects.get(id=restricted).allowed_origins, [])
        self.assertEqual(ApiKey.objects.get(id=unrestricted).allowed_origins, [])

    def test_the_website_can_be_removed_once_no_live_key_is_restricted(self):
        restricted = self.create_key(self.project["id"], "Production")["keyId"]
        self.call("post", "keys/" + restricted, {"restrictToWebsite": True})
        self.call("delete", "keys/" + restricted)
        unrestricted = self.create_key(self.project["id"], "Local")["keyId"]

        status, state = self.call("post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": ""}})

        self.assertEqual(status, 200, state)
        self.assertEqual(state["projects"][0]["websiteUrl"], "")
        self.assertEqual(ApiKey.objects.get(id=unrestricted).allowed_origins, [])

    def test_a_key_cannot_be_restricted_without_a_website(self):
        self.call("post", "projects/" + self.project["id"], {"project": {**PROJECT, "websiteUrl": ""}})
        key_id = self.create_key(self.project["id"])["keyId"]

        self.assertEqual(self.call("post", "keys/" + key_id, {"restrictToWebsite": True})[0], 400)

    def test_deleting_a_key_revokes_it_and_keeps_the_row(self):
        key_id = self.create_key(self.project["id"])["keyId"]

        status, state = self.call("delete", "keys/" + key_id)

        self.assertEqual(status, 200)
        self.assertEqual(state["projects"][0]["keys"], [])
        self.assertIsNotNone(ApiKey.objects.get(id=key_id).revoked_at)


class ListingTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.listing = Project.objects.create(
            submission_source=SubmissionSource.FORMSTACK,
            creator_email=self.user.email.upper(),
            project_name="Tehillim Circle",
            project_link="https://tehillimcircle.org",
            request_not_to_publish=False,
        )

    def test_deleting_the_account_revokes_keys_and_deletes_projects_and_claimed_listings(self):
        claimed = str(ApiProject.objects.create(profile=self.listing, owner=self.user).id)
        own = self.create_project()
        claimed_key = self.create_key(claimed)["keyId"]
        own_key = self.create_key(own["id"])["keyId"]

        user_id = self.user.id
        self.user.delete()
        self.user.id = user_id

        self.assertTrue(all(k.revoked_at for k in ApiKey.objects.filter(id__in=[claimed_key, own_key])))
        self.assertIsNone(ApiProject.objects.get(id=int(claimed)).owner)
        self.assertIsNotNone(ApiProject.objects.get(id=int(claimed)).deleted_at)
        self.assertIsNotNone(ApiProject.objects.get(id=int(own["id"])).deleted_at)
        listing = Project.objects.get(id=self.listing.id)
        self.assertTrue(listing.request_not_to_publish and not listing.is_published)
        self.assertIsNone(listing.deleted_at)
        self.assertFalse(ApiProject.objects.filter(profile_id=self.listing.id, deleted_at__isnull=True).exists())

    def test_deleting_a_linked_listing_project_unpublishes_the_listing(self):
        claimed = str(ApiProject.objects.create(profile=self.listing, owner=self.user).id)

        status, state = self.call("delete", "projects/" + claimed)

        self.assertEqual(status, 200, state)
        listing = Project.objects.get(id=self.listing.id)
        self.assertTrue(listing.request_not_to_publish and not listing.is_published)


class DeveloperSettingsOffTest(TestCase):
    """
    Without DEVELOPER_SETTINGS_ENABLED the developer routes don't exist.
    """

    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("devoff")
        purge_test_profiles(self.user)
        self.client.force_login(self.user)

    def tearDown(self):
        purge_test_profiles(self.user)

    def test_the_developer_api_is_not_found(self):
        for method, url in (
            ("get", "state"),
            ("post", "enable"),
            ("post", "confirmation"),
            ("post", "projects"),
            ("post", "projects/1/keys"),
            ("delete", "keys/1"),
        ):
            response = self.client.generic(
                method.upper(), "/api/developer/" + url, "{}", content_type="application/json"
            )
            self.assertEqual(response.status_code, 404, url)

    def test_the_confirmation_link_and_its_landing_page_are_not_found(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=False)
        key = developer.confirmation_for(self.user).key

        self.assertEqual(Client().get("/settings/developer/confirm-email/" + key).status_code, 404)
        self.assertEqual(Client().get("/settings/developer/email-confirmed").status_code, 404)
        self.assertFalse(EmailAddress.objects.get(user=self.user).verified)


@override_settings(DEVELOPER_SETTINGS_STAFF_ONLY=True)
class DeveloperSettingsStaffOnlyTest(DeveloperApiTestCase):
    """
    With DEVELOPER_SETTINGS_STAFF_ONLY, staff get developer settings and everyone else gets what
    they would with DEVELOPER_SETTINGS_ENABLED off.
    """

    def make_staff(self):
        self.user.is_staff = True
        self.user.save()

    def test_the_developer_api_is_not_found_for_non_staff(self):
        for method, url in (
            ("get", "state"),
            ("post", "enable"),
            ("post", "confirmation"),
            ("post", "projects"),
            ("post", "projects/1/keys"),
            ("delete", "keys/1"),
        ):
            response = self.client.generic(
                method.upper(), "/api/developer/" + url, "{}", content_type="application/json"
            )
            self.assertEqual(response.status_code, 404, url)

    def test_the_confirmation_link_is_not_found_for_non_staff(self):
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=False)
        key = developer.confirmation_for(self.user).key

        self.assertEqual(self.client.get("/settings/developer/confirm-email/" + key).status_code, 404)
        self.assertEqual(self.client.get("/settings/developer/email-confirmed").status_code, 404)
        self.assertFalse(EmailAddress.objects.get(user=self.user).verified)

    def test_the_developer_api_is_not_found_logged_out(self):
        self.assertEqual(Client().get("/api/developer/state").status_code, 404)

    def test_a_logged_out_visitor_is_sent_to_log_in_from_a_developer_page(self):
        for url in ("/settings/developer", "/settings/developer/projects/1"):
            response = Client().get(url)
            self.assertEqual(response.status_code, 302, url)
            self.assertEqual(response["Location"], "/login?next=" + url, url)

    def test_a_logged_out_post_to_a_developer_page_is_not_found(self):
        self.assertEqual(Client().post("/settings/developer").status_code, 404)

    @override_settings(DEVELOPER_SETTINGS_ENABLED=False)
    def test_a_logged_out_visitor_gets_a_404_with_the_flag_off(self):
        self.assertEqual(Client().get("/settings/developer").status_code, 404)

    def test_staff_get_the_developer_page_after_logging_in(self):
        self.make_staff()
        self.assertEqual(self.client.get("/settings/developer").status_code, 200)

    def test_staff_can_set_up_and_create_a_key(self):
        self.make_staff()
        self.set_up_developer()
        project = self.create_project()

        state = self.create_key(project["id"])

        self.assertEqual(len(next(p for p in state["projects"] if p["id"] == project["id"])["keys"]), 1)

    def test_staff_can_open_the_confirmation_link(self):
        self.make_staff()
        EmailAddress.objects.create(user=self.user, email=self.user.email, primary=True, verified=False)
        key = developer.confirmation_for(self.user).key

        self.assertEqual(self.client.get("/settings/developer/confirm-email/" + key).status_code, 302)
        self.assertTrue(EmailAddress.objects.get(user=self.user).verified)


def test_domain_of_is_the_host_without_www_scheme_or_port():
    from powered_by.developer import domain_of

    assert domain_of("https://Example.org/app?x=1") == "example.org"
    assert domain_of("https://www.example.org/") == "example.org"
    assert domain_of("http://example.org:8443/") == "example.org"
    assert domain_of("https://app.example.org") == "app.example.org"
    assert domain_of("https://wwwexample.org") == "wwwexample.org"
    assert domain_of("http://localhost:3000/") == "localhost"
    assert domain_of("https://bücher.example/app") == "xn--bcher-kva.example"
    assert domain_of("https://www.BÜCHER.example") == "xn--bcher-kva.example"
    assert domain_of("http://[::1]:8080/") == "[::1]"
    assert domain_of("http://[0:0::1]:80/") == "[::1]"
    assert domain_of("http://127.0.0.1:8000/") == "127.0.0.1"
    assert domain_of("https://www.example.org./") == "example.org"


def test_the_website_must_be_on_a_public_host_name():
    from powered_by.developer import InputError, clean_project_fields

    base = {"name": "Daf Portal", "visibility": "private"}
    for bad in (
        "http://localhost:3000",
        "https://127.0.0.1",
        "http://[::1]:8080/",
        "https://intranet",
        "https://example.org.",
        "https://exa_mple.org",
        "https://example.123",
        "ftp://example.org",
    ):
        with pytest.raises(InputError):
            clean_project_fields({**base, "websiteUrl": bad})
    for good in (
        "https://example.org",
        "http://www.example.org:8080/app?x=1",
        "https://bücher.example.de",
        "https://myapp.vercel.app",
        "https://example.xn--p1ai",
    ):
        assert clean_project_fields({**base, "websiteUrl": good})["websiteUrl"] == good


def test_check_restrictable_refuses_shared_hosts_and_single_labels():
    from powered_by.developer import InputError, check_restrictable

    for domain in ("vercel.app", "github.io", "co.uk", "co.il", "com.mx", "co.kr", "sites.google.com", "localhost"):
        with pytest.raises(InputError):
            check_restrictable(domain)
    for domain in ("myapp.vercel.app", "example.co.uk", "example.org", "127.0.0.1", "[::1]"):
        check_restrictable(domain)


class ProjectLockTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.project = self.create_project()

    def test_creating_a_key_locks_the_project_row(self):
        with CaptureQueriesContext(connection) as queries:
            self.create_key(self.project["id"])

        self.assertTrue(any("FOR UPDATE" in q["sql"] for q in queries))

    def test_deleting_a_project_locks_the_project_row(self):
        with CaptureQueriesContext(connection) as queries:
            self.call("delete", "projects/" + self.project["id"])

        self.assertTrue(any("FOR UPDATE" in q["sql"] for q in queries))

    def test_restricting_a_key_locks_the_project_row(self):
        key_id = self.create_key(self.project["id"])["keyId"]

        with CaptureQueriesContext(connection) as queries:
            status, _ = self.call("post", "keys/" + key_id, {"restrictToWebsite": True})

        self.assertEqual(status, 200)
        self.assertTrue(any("FOR UPDATE" in q["sql"] and '"api_project"' in q["sql"] for q in queries))

    def test_releasing_an_account_locks_its_project_rows_before_writing_profiles(self):
        with CaptureQueriesContext(connection) as queries:
            developer.release_account_projects(self.user)

        sqls = [q["sql"] for q in queries]
        lock = next(i for i, sql in enumerate(sqls) if "FOR UPDATE" in sql and '"api_project"' in sql)
        profile_write = next(
            i for i, sql in enumerate(sqls) if sql.startswith("UPDATE") and f'"{Project._meta.db_table}"' in sql
        )
        self.assertLess(lock, profile_write)


class ConfirmationLockTest(DeveloperApiTestCase):
    def test_reserving_a_confirmation_send_locks_the_account_row(self):
        with CaptureQueriesContext(connection) as queries:
            self.call("post", "confirmation")

        self.assertTrue(any("FOR UPDATE" in q["sql"] and "auth_user" in q["sql"] for q in queries))

    def test_cancelling_a_confirmation_locks_the_account_row(self):
        # A cancel rewrites the whole profile; unlocked, it could erase a concurrent send's timestamp.
        with CaptureQueriesContext(connection) as queries:
            self.call("delete", "confirmation")

        self.assertTrue(any("FOR UPDATE" in q["sql"] and "auth_user" in q["sql"] for q in queries))


@override_settings(DEVELOPER_SETTINGS_ENABLED=True)
class ConfirmationRaceTest(TransactionTestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("confrace")
        purge_test_profiles(self.user)

    def tearDown(self):
        purge_test_profiles(self.user)

    def test_concurrent_confirmation_requests_send_one_email(self):
        holding = threading.Event()
        release = threading.Event()
        first = []
        statuses = []

        class BlockingClock:
            """Stands in for developer.timezone: the first reservation stalls while holding the lock."""

            @staticmethod
            def now():
                if not first:
                    first.append(True)
                    holding.set()
                    assert release.wait(10)
                return timezone.now()

        def post():
            try:
                client = Client()
                client.force_login(self.user)
                response = client.post("/api/developer/confirmation", "", content_type="application/json")
                statuses.append(response.status_code)
            finally:
                connections.close_all()

        with patch.object(developer, "timezone", BlockingClock):
            one = threading.Thread(target=post)
            two = threading.Thread(target=post)
            one.start()
            self.assertTrue(holding.wait(10))
            two.start()
            two.join(0.5)
            self.assertTrue(two.is_alive(), "the second request must wait for the account lock")
            release.set()
            one.join(10)
            two.join(10)

        self.assertEqual(sorted(statuses), [200, 429])
        self.assertEqual(len(mail.outbox), 1)


@override_settings(DEVELOPER_SETTINGS_ENABLED=True)
class ConfirmationEmailChangeRaceTest(TransactionTestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("confemailrace")
        purge_test_profiles(self.user)
        self.old_email = self.user.email

    def tearDown(self):
        EmailAddress.objects.filter(user=self.user).delete()
        purge_test_profiles(self.user)

    def test_a_link_for_the_previous_address_cannot_undo_an_email_change_made_while_it_is_confirming(self):
        key = developer.confirmation_for(self.user).key
        in_window = threading.Event()
        release = threading.Event()
        first = []
        real_check = developer.is_account_email

        def check_then_stall(address):
            result = real_check(address)
            if not first:
                first.append(True)
                in_window.set()
                release.wait(10)
            return result

        def open_link():
            try:
                Client().get("/settings/developer/confirm-email/" + key)
            finally:
                connections.close_all()

        def change_email():
            try:
                with transaction.atomic():
                    User.objects.filter(pk=self.user.pk).update(email="new-address@example.org")
                    EmailAddress.objects.filter(user=self.user).delete()
                    EmailAddress.objects.create(
                        user=self.user, email="new-address@example.org", primary=False, verified=False
                    )
            finally:
                connections.close_all()

        with patch.object(developer, "is_account_email", check_then_stall):
            link = threading.Thread(target=open_link)
            change = threading.Thread(target=change_email)
            link.start()
            self.assertTrue(in_window.wait(10))
            change.start()
            change.join(0.5)
            release.set()
            link.join(10)
            change.join(10)

        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "new-address@example.org")
        self.assertFalse(EmailAddress.objects.filter(user=self.user, email=self.old_email.lower()).exists())


@override_settings(DEVELOPER_SETTINGS_ENABLED=True)
class KeyCreationRaceTest(TransactionTestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("devrace")
        purge_test_profiles(self.user)
        # A TransactionTestCase flush empties api_tier, and an API project needs its tier.
        ApiTier.objects.get_or_create(id="developer", defaults={"name": "Developer", "per_minute_per_project": 1})
        self.project = make_api_project(self.user, is_published=False)

    def tearDown(self):
        ApiKey.objects.filter(project=self.project).delete()
        profile = self.project.profile
        self.project.delete()
        profile.delete()
        purge_test_profiles(self.user)

    def test_create_key_waits_for_a_delete_in_progress_and_then_finds_no_project(self):
        deleting = threading.Event()
        release = threading.Event()
        outcome = {}

        class BlockingClock:
            """Stands in for developer.timezone: delete_project reads the clock after taking the lock."""

            @staticmethod
            def now():
                deleting.set()
                assert release.wait(10)
                return timezone.now()

        def delete():
            try:
                with patch.object(developer, "timezone", BlockingClock):
                    developer.delete_project(self.user, self.project.id)
            except BaseException as e:
                outcome["delete"] = e
            finally:
                connections.close_all()

        def create():
            try:
                developer.create_key(self.user, self.project.id, "Late")
            except BaseException as e:
                outcome["create"] = e
            finally:
                connections.close_all()

        deleter = threading.Thread(target=delete)
        creator = threading.Thread(target=create)
        deleter.start()
        self.assertTrue(deleting.wait(10))
        creator.start()
        creator.join(0.5)
        self.assertTrue(creator.is_alive(), "create_key must wait for the project row lock")

        release.set()
        deleter.join(10)
        creator.join(10)

        self.assertNotIn("delete", outcome)
        self.assertIsInstance(outcome.get("create"), LookupError)
        self.assertFalse(ApiKey.objects.filter(project=self.project, revoked_at__isnull=True).exists())
        self.assertFalse(ApiKey.objects.filter(project=self.project).exists())


class KeyRestrictionRaceTest(TransactionTestCase):
    """A second writer waits for update_project's project lock, then must see the profile update_project wrote."""

    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("devrestrictrace")
        purge_test_profiles(self.user)
        ApiTier.objects.get_or_create(id="developer", defaults={"name": "Developer", "per_minute_per_project": 1})
        self.project = make_api_project(self.user, is_published=False, project_link=PROJECT["websiteUrl"])
        self.key = ApiKey.objects.create(project=self.project, label="Production")

    def tearDown(self):
        ApiKey.objects.filter(project=self.project).delete()
        profile = self.project.profile
        self.project.delete()
        profile.delete()
        purge_test_profiles(self.user)

    def wait_until_a_backend_waits_on_a_lock(self):
        with connection.cursor() as cursor:
            for _ in range(100):
                cursor.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock' AND pid <> pg_backend_pid()"
                )
                if cursor.fetchone()[0]:
                    return
                time.sleep(0.05)
        self.fail("the second writer never waited for the project row lock")

    def race(self, website, second_writer):
        """Runs update_project to `website`, holding its lock until second_writer is waiting on it."""
        holding, release, outcome = threading.Event(), threading.Event(), {}
        clean = developer.clean_project_fields

        def blocking_clean(data):
            # update_project cleans the fields after taking the lock: hold the lock here.
            holding.set()
            assert release.wait(10)
            return clean(data)

        def run(name, call):
            try:
                call()
            except BaseException as e:
                outcome[name] = e
            finally:
                connections.close_all()

        def first():
            with patch.object(developer, "clean_project_fields", blocking_clean):
                developer.update_project(self.user, self.project.id, {**PROJECT, "websiteUrl": website})

        threads = [
            threading.Thread(target=run, args=("first", first)),
            threading.Thread(target=run, args=("second", second_writer)),
        ]
        try:
            threads[0].start()
            self.assertTrue(holding.wait(10))
            threads[1].start()
            self.wait_until_a_backend_waits_on_a_lock()
        finally:
            release.set()
            for thread in threads:
                thread.join(10)
        self.assertNotIn("first", outcome)
        return outcome.get("second")

    def test_restricting_a_key_waits_for_a_website_removal_and_then_sees_no_website(self):
        error = self.race("", lambda: developer.set_key_restriction(self.user, self.key.id, True))

        self.assertIsInstance(error, developer.InputError)
        self.assertEqual(ApiKey.objects.get(id=self.key.id).allowed_origins, [])

    def test_an_edit_waiting_for_a_website_change_moves_restricted_keys_from_the_new_website(self):
        developer.set_key_restriction(self.user, self.key.id, True)

        # The waiting edit puts the original website back; it must see the website the first edit wrote.
        error = self.race(
            "https://new.example.org", lambda: developer.update_project(self.user, self.project.id, PROJECT)
        )

        self.assertIsNone(error)
        self.assertEqual(ApiProject.objects.get(id=self.project.id).profile.project_link, PROJECT["websiteUrl"])
        self.assertEqual(ApiKey.objects.get(id=self.key.id).allowed_origins, ["dafportal.org"])
