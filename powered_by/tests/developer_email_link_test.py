"""
The emailed confirmation link for a browser on the new reader: Django opens the link, and the new reader's page asks what it did.
"""

import json
import time
from datetime import timedelta
from unittest.mock import patch

from django.test import Client, override_settings

from powered_by import developer
from powered_by.tests.developer_api_test import DeveloperApiTestCase
from reader.conftest import page_props

LINK_API = "/api/developer/email-link"
LINK_PAGE = "/settings/developer/email-link"


@override_settings(READER_OPTIN=True)
@patch("powered_by.developer_views.reader_choice.next_disabled", return_value=False)
class NewReaderLinkTest(DeveloperApiTestCase):
    def link_key(self, age=timedelta(0)):
        with patch("django.core.signing.time.time", return_value=time.time() - age.total_seconds()):
            return developer.confirmation_for(self.user).key

    def new_reader(self):
        client = Client()  # no login: the link may be opened anywhere
        client.cookies["reader_version"] = "next"
        return client

    def open(self, client, key):
        return client.get("/settings/developer/confirm-email/" + key)

    def outcome(self, client):
        response = client.get(LINK_API)
        self.assertEqual(response.status_code, 200)
        self.assertIn("no-store", response["Cache-Control"])
        return json.loads(response.content)["link"]

    def test_a_dead_link_sends_the_new_reader_to_its_page_without_the_key_in_the_address(self, _):
        client, key = self.new_reader(), self.link_key(age=timedelta(days=4))

        response = self.open(client, key)

        self.assertEqual((response.status_code, response["Location"]), (302, LINK_PAGE))
        self.assertEqual(response["X-Frame-Options"], "DENY")
        self.assertIn("csrftoken", response.cookies)  # the page posts for a new link
        expected = {"status": "expired", "key": key, "account": self.user.id}
        self.assertEqual(self.outcome(client), expected)
        self.assertEqual(self.outcome(client), expected)  # a reload shows the same page

    def test_a_working_link_confirms_and_names_its_account_once(self, _):
        client = self.new_reader()

        response = self.open(client, self.link_key())

        self.assertEqual((response.status_code, response["Location"]), (302, "/settings/developer/email-confirmed"))
        self.assertTrue(self.call("get", "state")[1]["emailVerified"])
        self.assertEqual(self.outcome(client), {"status": "confirmed", "account": self.user.id})
        self.assertIsNone(self.outcome(client))

    def test_an_invalid_link_is_not_found_and_leaves_no_outcome(self, _):
        client = self.new_reader()

        self.assertEqual(self.open(client, "not-a-key").status_code, 404)
        self.assertIsNone(self.outcome(client))

    def test_the_outcome_belongs_to_the_session_that_opened_the_link(self, _):
        self.open(self.new_reader(), self.link_key(age=timedelta(days=4)))

        self.assertIsNone(self.outcome(self.new_reader()))

    def test_social_visitors_are_on_the_new_reader_too(self, _):
        client = Client()
        client.cookies["reader_social"] = "1"

        self.assertEqual(self.open(client, self.link_key(age=timedelta(days=4))).status_code, 302)

    def test_the_classic_reader_still_gets_the_page_at_the_links_own_address(self, _):
        response = self.open(Client(), self.link_key(age=timedelta(days=4)))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(page_props(response.content.decode("utf-8"))["initialDeveloperEmailLink"]["status"], "expired")

    def test_the_cookie_does_nothing_where_the_choice_is_not_offered_or_is_switched_off(self, next_disabled):
        key = self.link_key(age=timedelta(days=4))
        with override_settings(READER_OPTIN=False):
            self.assertEqual(self.open(self.new_reader(), key).status_code, 200)
        next_disabled.return_value = True
        self.assertEqual(self.open(self.new_reader(), key).status_code, 200)

    def test_djangos_own_copy_of_the_page_shows_the_outcome_and_cannot_be_framed(self, _):
        client, key = self.new_reader(), self.link_key(age=timedelta(days=4))
        self.open(client, key)

        response = client.get(LINK_PAGE)

        self.assertEqual((response.status_code, response["X-Frame-Options"]), (200, "DENY"))
        link = page_props(response.content.decode("utf-8"))["initialDeveloperEmailLink"]
        self.assertEqual(link, {"status": "expired", "key": key, "account": self.user.id})

    def test_the_page_without_an_outcome_goes_to_developer_settings(self, _):
        self.assertEqual(Client().get(LINK_PAGE)["Location"], "/settings/developer")

    # open to everyone: with the staff-only audience a signed-out browser is taken off the new reader by the first response
    @patch("sefaria.helper.reader_choice.audience", return_value="all")
    def test_an_already_used_link_says_so(self, *_):
        client, key = self.new_reader(), self.link_key()
        self.open(client, key)

        self.open(client, key)

        self.assertEqual(self.outcome(client)["status"], developer.LinkStatus.ALREADY_CONFIRMED)
