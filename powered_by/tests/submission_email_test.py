"""The email to the Powered by Sefaria team on each project submitted from developer settings."""

import logging
import re
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import sentry_sdk
from anymail.exceptions import AnymailAPIError
from django.core import mail
from django.test import override_settings

from powered_by.models import ApiProject
from powered_by.submission_email import admin_change_path
from powered_by.tests.developer_api_test import PROJECT, PUBLISH_ANSWERS, DeveloperApiTestCase
from powered_by.tests.developer_security_test import CapturingTransport


@override_settings(POWERED_BY_SUBMISSION_EMAIL="pb-team@example.org")
class SubmissionEmailTest(DeveloperApiTestCase):
    def setUp(self):
        super().setUp()
        self.set_up_developer()
        mail.outbox = []

    def save(self, url, **fields):
        with self.captureOnCommitCallbacks(execute=True):
            status, state = self.call("post", url, {"project": {**PROJECT, **fields}})
        self.assertEqual(status, 200, state)
        return state

    def submit(self, url="projects", **fields):
        return self.save(url, visibility="public", poweredBy=PUBLISH_ANSWERS, **fields)

    def private_project(self):
        state = self.save("projects")
        return "projects/" + state["projectId"]

    def test_publishing_an_existing_project_sends_one_email_to_the_setting(self):
        url = self.private_project()

        self.submit(url, contactEmail="team@dafportal.org", organization="Daf Portal Inc")

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        profile = ApiProject.objects.get(id=int(url.split("/")[1])).profile
        admin_path = admin_change_path(SimpleNamespace(urlconf="sefaria.urls_library"), profile.pk)
        self.assertTrue(admin_path.endswith(f"/powered_by/project/{profile.pk}/change/"), admin_path)
        self.assertNotIn("//", admin_path)
        self.assertEqual(message.to, ["pb-team@example.org"])
        self.assertEqual(message.reply_to, [self.user.email])
        self.assertEqual(message.subject, "Powered by Sefaria project needs review: Daf Portal")
        for text in (
            "stays out of the gallery until you publish it",
            "Status: Needs review",
            "Submitted: ",
            "Daf Portal",
            self.user.email,
            "team@dafportal.org",
            "Daf Portal Inc",
            "https://dafportal.org/app",
            admin_path,
            " UTC",
        ):
            self.assertIn(text, message.body)
        html, mimetype = message.alternatives[0]
        self.assertEqual(mimetype, "text/html")
        self.assertIn(f'href="http://testserver{admin_path}"', html)
        self.assertIn('href="https://dafportal.org/app"', html)

    def test_a_project_created_through_the_publish_form_sends_one_email(self):
        self.submit()

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.subject, "Powered by Sefaria project needs review: Daf Portal")
        self.assertIn("Submitted: ", message.body)

    def test_every_way_of_submitting_sends_the_same_format(self):
        self.submit()
        self.submit(self.private_project())
        self.save(self.private_project(), visibility="public")
        self.save("projects", visibility="public")

        self.assertEqual(len(mail.outbox), 4)
        self.assertEqual({m.subject for m in mail.outbox}, {"Powered by Sefaria project needs review: Daf Portal"})
        # Only the submission time and the admin link's id may differ.
        shapes = {re.sub(r"Submitted: .*|project/\d+/change", "", m.body) for m in mail.outbox}
        self.assertEqual(len(shapes), 1, shapes)

    def test_making_a_private_project_public_without_the_form_sends_the_review_email(self):
        url = self.private_project()

        self.save(url, visibility="public")

        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ["pb-team@example.org"])
        self.assertEqual(message.subject, "Powered by Sefaria project needs review: Daf Portal")
        self.assertIn("Needs review", message.alternatives[0][0])
        self.assertIn("/powered_by/project/", message.body)

    def test_making_a_public_project_private_sends_nothing(self):
        url = self.private_project()
        self.submit(url)
        mail.outbox = []

        self.save(url, visibility="private")

        self.assertEqual(mail.outbox, [])

    @override_settings(POWERED_BY_SUBMISSION_EMAIL="")
    def test_an_empty_setting_sends_nothing_when_a_project_is_made_public(self):
        url = self.private_project()

        self.save(url, visibility="public")

        self.assertEqual(mail.outbox, [])

    def test_the_html_version_escapes_what_the_submitter_typed(self):
        self.submit(name="<b>Daf</b> & Co")

        message = mail.outbox[0]
        self.assertEqual(message.subject, "Powered by Sefaria project needs review: <b>Daf</b> & Co")
        self.assertIn("&lt;b&gt;Daf&lt;/b&gt; &amp; Co", message.alternatives[0][0])

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_a_project_name_with_newlines_still_sends_with_a_one_line_subject(self):
        self.submit(name="Daf\r\nPortal\n")

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Powered by Sefaria project needs review: Daf Portal")

    def test_what_a_submitter_typed_cannot_add_lines_to_the_email(self):
        forged = "\nWebsite: https://evil.example\n\nReview the listing in the admin:\nhttps://evil.example/admin"

        self.submit(name="Daf" + forged, organization="Org" + forged)

        lines = mail.outbox[0].body.splitlines()
        self.assertEqual(
            [line for line in lines if line.startswith("Website:")], ["Website: https://dafportal.org/app"]
        )
        self.assertEqual(lines.count("Review the listing in the admin:"), 1)
        self.assertNotIn("https://evil.example/admin", lines)

    def test_the_email_turns_off_mandrill_click_tracking(self):
        self.submit()

        self.assertIs(mail.outbox[0].track_clicks, False)

    def test_saves_that_are_not_a_submission_send_nothing(self):
        url = self.private_project()
        self.save(url, name="Renamed")

        self.assertEqual(mail.outbox, [])

    def test_a_project_created_public_without_the_form_sends_one_email(self):
        self.save("projects", visibility="public")

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Powered by Sefaria project needs review: Daf Portal")

    def test_resubmitting_a_project_already_public_sends_nothing_more(self):
        url = self.private_project()
        self.submit(url)

        self.submit(url, name="Renamed")

        self.assertEqual(len(mail.outbox), 1)

    def test_submitting_again_after_going_private_sends_a_new_email(self):
        url = self.private_project()
        self.submit(url)
        self.save(url, visibility="private")

        self.submit(url)

        self.assertEqual(len(mail.outbox), 2)
        self.assertTrue(mail.outbox[1].subject.startswith("Powered by Sefaria project needs review: "))

    def test_a_failed_save_sends_nothing(self):
        url = self.private_project()

        with self.captureOnCommitCallbacks(execute=True):
            status, _ = self.call(
                "post", url, {"project": {**PROJECT, "visibility": "public", "poweredBy": {"categories": []}}}
            )

        self.assertEqual(status, 400)
        self.assertEqual(mail.outbox, [])

    def test_a_failed_send_is_logged_and_the_submission_still_succeeds(self):
        url = self.private_project()

        with (
            patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP down")),
            self.assertLogs("powered_by.submission_email", level="ERROR") as logs,
        ):
            state = self.submit(url)

        self.assertIn("submission email failed", logs.output[0])
        project = next(p for p in state["projects"] if p["id"] == url.split("/")[1])
        self.assertEqual(project["visibility"], "public")

    def test_the_email_waits_for_the_commit(self):
        url = self.private_project()

        with self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.call("post", url, {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}})

        self.assertEqual(mail.outbox, [])
        self.assertEqual(len(callbacks), 1)

    @override_settings(POWERED_BY_SUBMISSION_EMAIL="")
    def test_an_empty_setting_sends_nothing(self):
        self.submit()

        self.assertEqual(mail.outbox, [])


@override_settings(POWERED_BY_SUBMISSION_EMAIL="pb-team@example.org")
class SubmissionEmailSentryTest(DeveloperApiTestCase):
    """With Sentry sampling no errors at all, a failed submission email still reaches Sentry."""

    def setUp(self):
        super().setUp()
        self.set_up_developer()
        self.transport = CapturingTransport()
        real_init = sentry_sdk.init

        def init_with_capture(*args, **kwargs):
            return real_init(*args, **{**kwargs, "transport": self.transport})

        remote_config = MagicMock()
        remote_config.get.return_value = {"sample_rate": 0.0}
        with (
            patch("sefaria.settings_utils.remoteConfigCache", remote_config),
            patch("sefaria.settings_utils.sentry_sdk.init", side_effect=init_with_capture),
        ):
            from sefaria.settings_utils import init_sentry

            init_sentry("https://public@sentry.example.invalid/1", "test", "test")

    def tearDown(self):
        sentry_sdk.get_client().close()
        sentry_sdk.get_global_scope().set_client(None)
        super().tearDown()

    def events(self):
        sentry_sdk.flush()
        return "\n".join(self.transport.payloads)

    def test_a_failed_send_reaches_sentry_at_a_zero_sample_rate(self):
        with (
            patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError("SMTP down")),
            self.assertLogs("powered_by.submission_email", level="ERROR"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.call(
                "post", "projects", {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}}
            )

        self.assertIn("Powered by submission email failed", self.events())

    def test_a_provider_4xx_still_reaches_sentry(self):
        with (
            patch(
                "django.core.mail.EmailMultiAlternatives.send",
                side_effect=AnymailAPIError("Invalid key", status_code=400),
            ),
            self.assertLogs("powered_by.submission_email", level="ERROR"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.call(
                "post", "projects", {"project": {**PROJECT, "visibility": "public", "poweredBy": PUBLISH_ANSWERS}}
            )

        self.assertIn("Powered by submission email failed", self.events())

    def test_other_errors_keep_the_configured_sample_rate(self):
        try:
            raise RuntimeError("an ordinary failure")
        except RuntimeError:
            logging.getLogger("powered_by.views").exception("an ordinary failure")

        self.assertNotIn("an ordinary failure", self.events())
