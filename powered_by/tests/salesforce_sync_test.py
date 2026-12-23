"""
Sending developers and Powered by submissions to Salesforce: what each rule sends and doesn't, against an in-memory
org (fake_salesforce). No network.
"""

import json
import logging
import time
from datetime import UTC, datetime
from io import StringIO
from types import SimpleNamespace
from unittest import mock

import pytest
import requests
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.utils import timezone

from powered_by import developer, salesforce_queue, salesforce_report, salesforce_sync, tasks
from powered_by.models import ApiKey, ApiProject, Project, SalesforceSync, SubmissionSource
from powered_by.salesforce_client import SalesforceClient, SalesforceError, soql_quote
from powered_by.tests.admin_test import admin_url, form_data
from powered_by.tests.fake_salesforce import APP_USER, PROJECT, URL, FakeSalesforce, error, picklist, response
from reader.conftest import create_test_user, purge_test_profiles

SETTINGS = {
    "SALESFORCE_DEVELOPER_SYNC_ENABLED": True,
    "CRM_TYPE": "SALESFORCE",
    "SALESFORCE_BASE_URL": URL,
    "SALESFORCE_CLIENT_ID": "client",
    "SALESFORCE_CLIENT_SECRET": "secret",
    "CELERY_ENABLED": True,
}
COMMAND = "sync_developers_to_salesforce"


@override_settings(**SETTINGS)
class SalesforceTestCase(TestCase):
    def setUp(self):
        self.org = FakeSalesforce()
        self.profiles = {}
        for target in (
            mock.patch("powered_by.salesforce_client.requests.Session", self.session),
            mock.patch.object(salesforce_sync, "_profile_document", self.profiles.get),
            mock.patch.object(salesforce_sync, "developer_ids", lambda: list(self.profiles)),  # noqa: PT008
            mock.patch.object(time, "sleep"),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.reports = []
        report = mock.patch.object(
            salesforce_report.sentry_sdk, "capture_exception", lambda e: self.reports.append(str(e))
        )
        report.start()
        self.addCleanup(report.stop)

    def session(self):
        return SimpleNamespace(request=self.org.request, post=self.org.post, headers={})

    def developer(self, email="owner@example.com", sf_app_user_id=None, **profile):
        user = User.objects.create_user(username=email, email=email, first_name="Tova", last_name="Levi")
        self.profiles[user.id] = {
            "sf_app_user_id": sf_app_user_id,
            "settings": {
                "developer_enabled": True,
                "developer_profile": {"description": "Teacher and coder", "technicalLevel": "very", **profile},
                "interface_language": "hebrew",
            },
        }
        return user

    def project(self, owner=None, public=True, **fields):
        fields = {
            "submission_source": SubmissionSource.DEVELOPER_SETTINGS,
            "submission_date": datetime(2026, 12, 1, 12, tzinfo=UTC),
            "project_name": "Daf Portal",
            "project_link": "https://dafportal.example.org",
            "creator_email": owner.email if owner else "submitter@example.com",
            "request_not_to_publish": not public,
            "is_published": False,
            **fields,
        }
        project = Project.objects.create(**fields)
        if owner:
            ApiProject.objects.create(profile=project, owner=owner, contact_email="contact@example.com")
        return project

    def key(self, project):
        return ApiKey.objects.create(project=project.api_projects.get(), label="My laptop")

    def sync(self, user=None, project=None):
        client = SalesforceClient()
        if user:
            salesforce_sync.sync_account(client, user.id)
        if project:
            salesforce_sync.sync_project(client, project.id)

    def contact_of(self, user):
        app_user = next(
            r for r in self.org.records[APP_USER].values() if r.get("Sefaria_App_User_Id__c") == str(user.id)
        )
        return self.org.records["Contact"][app_user["Contact__c"]]

    def run_command(self, *args):
        out, err = StringIO(), StringIO()
        try:
            call_command(COMMAND, *args, stdout=out, stderr=err)
        except CommandError as e:
            return out.getvalue() + err.getvalue() + str(e), True
        return out.getvalue() + err.getvalue(), False


class DeveloperTest(SalesforceTestCase):
    def test_a_new_developer_gets_an_app_user_and_a_contact_without_a_key(self):
        user = self.developer()

        self.sync(user)

        app_user = self.org.only(APP_USER)
        self.assertEqual(app_user["Sefaria_App_User_Id__c"], str(user.id))
        self.assertEqual(app_user["Sefaria_App_Email__c"], "owner@example.com")
        self.assertEqual(app_user["Hebrew_English__c"], "Hebrew")
        self.assertIs(self.contact_of(user)["Has_API_Key__c"], False)
        self.assertNotIn("Technology_Developer_Updates__c", self.contact_of(user))

    def test_has_api_key_follows_the_live_keys(self):
        user = self.developer()
        key = self.key(self.project(user, public=False))
        self.sync(user)
        self.assertIs(self.contact_of(user)["Has_API_Key__c"], True)

        key.revoked_at = timezone.now()
        key.save()
        self.sync(user)

        self.assertIs(self.contact_of(user)["Has_API_Key__c"], False)

    def test_a_second_run_makes_no_request_for_an_unchanged_account(self):
        user = self.developer(developerNews=True)
        self.sync(user)
        self.org.calls.clear()

        self.sync(user)

        self.assertEqual(self.org.calls, [])

    def test_an_account_that_is_not_a_developer_is_not_sent(self):
        user = self.developer()
        self.profiles[user.id]["settings"]["developer_enabled"] = False

        self.sync(user)

        self.assertEqual(self.org.calls, [])
        self.assertFalse(SalesforceSync.objects.exists())

    def test_the_contact_keeps_its_key_while_another_account_of_the_same_person_has_one(self):
        contact = self.org.add("Contact", Email="x@example.com")
        first, second = self.developer("a@example.com"), self.developer("b@example.com")
        for user in (first, second):
            self.org.add(APP_USER, Sefaria_App_User_Id__c=str(user.id), Contact__c=contact)
        self.key(self.project(first, public=False))
        self.sync(first)

        self.sync(second)

        self.assertIs(self.org.records["Contact"][contact]["Has_API_Key__c"], True)


class NewsletterTest(SalesforceTestCase):
    def status(self, user):
        contact = self.contact_of(user)
        return contact.get("Technology_Developer_Updates__c"), contact.get("Technology_Developer_Updates_Status__c")

    def answer(self, user, news):
        self.profiles[user.id]["settings"]["developer_profile"]["developerNews"] = news
        self.sync(user)

    def test_only_a_change_of_the_answer_is_sent(self):
        user = self.developer(developerNews=False)
        self.sync(user)
        self.assertEqual(self.status(user), (None, None))

        self.answer(user, True)
        self.assertEqual(self.status(user), (True, "Subscribed"))

        self.answer(user, False)
        self.assertEqual(self.status(user), (False, "Unsubscribed"))

    def test_someone_who_unsubscribed_elsewhere_is_not_resubscribed(self):
        user = self.developer(developerNews=True)
        self.sync(user)
        self.contact_of(user)["Technology_Developer_Updates_Status__c"] = "Unsubscribed"

        self.key(self.project(user, public=False))
        self.sync(user)

        self.assertIs(self.contact_of(user)["Has_API_Key__c"], True)
        self.assertEqual(self.status(user)[1], "Unsubscribed")

    def test_a_failed_send_does_not_count_as_sent(self):
        user = self.developer(developerNews=True)
        self.org.objects["Contact"].pop("Technology_Developer_Updates__c")
        with self.assertRaises(SalesforceError):
            self.sync(user)
        self.org.objects["Contact"]["Technology_Developer_Updates__c"] = {"length": 1, "restrictedPicklist": False}

        self.sync(user)

        self.assertEqual(self.status(user), (True, "Subscribed"))


class AppUserLookupTest(SalesforceTestCase):
    def test_the_stored_app_user_is_given_our_id_and_nothing_else(self):
        record_id = self.org.add(APP_USER, First_Name__c="Edited in Salesforce")
        user = self.developer(sf_app_user_id=record_id)

        self.sync(user)

        app_user = self.org.only(APP_USER)
        self.assertEqual(app_user["Sefaria_App_User_Id__c"], str(user.id))
        self.assertEqual(app_user["First_Name__c"], "Edited in Salesforce")

    def test_a_stored_id_from_another_org_falls_through_to_the_email(self):
        record_id = self.org.add(APP_USER, Sefaria_App_Email__c="Owner@Example.com")
        user = self.developer(sf_app_user_id="b00000000000000001")

        self.sync(user)

        self.assertEqual(self.org.only(APP_USER)["Id"], record_id)

    def test_an_app_user_of_another_account_is_never_taken_over(self):
        other = self.org.add(APP_USER, Sefaria_App_User_Id__c="1", Sefaria_App_Email__c="owner@example.com")
        user = self.developer(sf_app_user_id=other)

        self.sync(user)

        self.assertEqual(self.org.records[APP_USER][other]["Sefaria_App_User_Id__c"], "1")
        self.assertEqual(len(self.org.records[APP_USER]), 2)

    def test_two_app_users_with_the_email_are_left_alone(self):
        for _ in range(2):
            self.org.add(APP_USER, Sefaria_App_Email__c="owner@example.com")
        user = self.developer()
        project = self.project(user)

        with self.assertRaises(SalesforceError):
            self.sync(user)

        self.assertEqual(len(self.org.records[APP_USER]), 2)
        self.assertIn("2 app users", SalesforceSync.objects.get(kind="account").last_error)
        self.assertEqual(self.org.only(PROJECT)["Sefaria_Project_ID__c"], str(project.id))

    def test_an_email_is_escaped_and_never_in_a_url(self):
        user = self.developer("o'neil@example.com")
        record_id = self.org.add(APP_USER, Sefaria_App_Email__c="o'neil@example.com")

        self.sync(user)

        self.assertEqual(self.org.only(APP_USER)["Id"], record_id)
        self.assertFalse([path for _, path, _ in self.org.calls if "example.com" in path])
        self.assertEqual(soql_quote("a\\' OR 'x"), "'a\\\\\\' OR \\'x'")

    def test_state_from_another_org_is_ignored(self):
        user = self.developer(developerNews=True)
        self.sync(user)
        SalesforceSync.objects.update(salesforce_url="https://live.example.com", salesforce_id="b00000000000000001")
        self.org.records.clear()

        self.sync(user)

        self.assertIs(self.contact_of(user)["Technology_Developer_Updates__c"], True)


class SubmissionTest(SalesforceTestCase):
    def test_a_submission_is_sent_with_mapped_values_and_the_owners_contact(self):
        user = self.developer()
        project = self.project(
            user,
            purpose="school",
            project_category="extensions,learning",
            sefaria_tools_used=["Sefaria API", "Sefaria Patot", "Sefaria ML models on HuggingFace", "My own tool"],
            project_reach="poc",
            anything_else="Thanks",
            organization="Yeshiva",
            job_title="Teacher",
        )

        self.sync(user)

        record = self.org.only(PROJECT)
        self.assertEqual(record["Sefaria_Project_ID__c"], str(project.id))
        self.assertEqual(record["Project_Purpose__c"], "School")
        self.assertEqual(record["Project_Type__c"], "Extensions & API Integrations;Learning & Study Tools")
        self.assertEqual(record["Sefaria_Tools__c"], "Sefaria API;Patot;ML models on HuggingFace;Other")
        self.assertEqual(record["Users_per_Month__c"], "None, it's mostly a proof of concept")
        self.assertEqual(record["Technical_Level__c"], "Very technical")
        self.assertEqual(record["Personal_Description__c"], "Teacher and coder")
        self.assertEqual(record["Listing_Status__c"], "Under Review")
        self.assertEqual(record["Submission_Date__c"], "2026-12-01")
        self.assertEqual(record["Contact__c"], self.contact_of(user)["Id"])
        self.assertIs(record["Needs_Manual_Review__c"], False)

    def test_the_owners_contact_replaces_the_one_salesforce_matched_by_email(self):
        user = self.developer()
        self.sync(user)
        wrong = self.org.add("Contact", Email="typed@example.com")
        self.project(user, creator_email="typed@example.com")

        self.sync(user)

        self.assertNotEqual(self.org.only(PROJECT)["Contact__c"], wrong)
        self.assertEqual(self.org.only(PROJECT)["Contact__c"], self.contact_of(user)["Id"])

    def test_only_submissions_are_sent(self):
        user = self.developer()
        self.key(self.project(user, public=False))
        self.project(submission_source=SubmissionSource.IN_THE_WILD)
        self.project(submission_source=SubmissionSource.MANUAL)
        staff = self.project(user)
        deleted = self.project(user)
        developer.soft_delete(deleted.api_projects.get())
        staff.api_projects.update(tier_id="internal")

        output, failed = self.run_command()

        self.assertFalse(failed, output)
        self.assertEqual(self.org.records[PROJECT], {})
        self.assertIs(self.contact_of(user)["Has_API_Key__c"], True)

    def test_a_formstack_submission_without_an_owner_is_sent(self):
        project = self.project(submission_source=SubmissionSource.FORMSTACK, public=False)

        self.sync(project=project)

        record = self.org.only(PROJECT)
        self.assertEqual(record["Listing_Status__c"], "Private")
        self.assertIs(record["Needs_Manual_Review__c"], True)

    def test_a_project_once_public_is_sent_as_private(self):
        project = self.project(public=False, consent_withdrawn_at=timezone.now())

        self.sync(project=project)

        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Private")

    def test_later_changes_follow_and_an_emptied_answer_is_cleared(self):
        user = self.developer()
        project = self.project(user, organization="Yeshiva")
        self.sync(user)
        project.is_published = True
        project.organization = ""
        project.save()
        self.sync(user)
        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Published")
        self.assertIsNone(self.org.only(PROJECT)["OrganizationCompany__c"])

        project.request_not_to_publish = True
        project.save()
        self.sync(user)
        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Private")

        developer.soft_delete(project.api_projects.get())
        self.sync(user)
        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Deleted")
        self.org.calls.clear()
        self.sync(user)
        self.assertEqual(self.org.writes, [])

    def test_a_row_removed_in_the_admin_becomes_deleted(self):
        project = self.project(submission_source=SubmissionSource.FORMSTACK)
        self.sync(project=project)
        project_id = project.id
        project.delete()

        output, failed = self.run_command()

        self.assertFalse(failed, output)
        record = self.org.only(PROJECT)
        self.assertEqual((record["Sefaria_Project_ID__c"], record["Listing_Status__c"]), (str(project_id), "Deleted"))

    def test_an_org_without_the_optional_fields_gets_them_once_it_has_them(self):
        status = self.org.objects[PROJECT].pop("Listing_Status__c")
        self.org.objects[PROJECT].pop("Submission_Date__c")
        project = self.project()
        self.sync(project=project)
        self.assertNotIn("Listing_Status__c", self.org.only(PROJECT))

        self.org.objects[PROJECT]["Listing_Status__c"] = status
        self.sync(project=project)

        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Under Review")

    def test_values_are_cut_and_unknown_choices_dropped_when_there_is_no_other(self):
        self.org.objects[PROJECT]["Project_Purpose__c"] = picklist(["Personal"])
        project = self.project(project_desc="line\n" * 100, project_why="\U0001f600" * 10, purpose="school")
        self.org.objects[PROJECT]["Inspiration__c"]["length"] = 5

        self.sync(project=project)

        record = self.org.only(PROJECT)
        self.assertLessEqual(len(record["Project_Description__c"].replace("\n", "\r\n")), 255)
        self.assertEqual(record["Inspiration__c"], "\U0001f600" * 2)
        self.assertNotIn("Project_Purpose__c", record)

    def test_what_must_never_be_sent_is_not(self):
        user = self.developer(additionalEmail="additional@example.com")
        key = self.key(self.project(user, notes="Staff note", salesforce_id="soft-id"))

        self.sync(user)

        sent = self.org.written()
        for secret in (
            key.key,
            key.key[:10],
            "My laptop",
            "Staff note",
            "soft-id",
            "contact@example.com",
            "additional@example.com",
        ):
            self.assertNotIn(secret, sent)
        stored = json.dumps(list(SalesforceSync.objects.values()), default=str)
        for answer in ("Daf Portal", "owner@example.com", "Teacher and coder", key.key[:10]):
            self.assertNotIn(answer, stored)


class AdoptionTest(SalesforceTestCase):
    def imported(self, name="  daf PORTAL ", **fields):
        return self.org.add(PROJECT, Email__c="submitter@example.com", Project_Name__c=name, **fields)

    def formstack(self, **fields):
        return self.project(submission_source=SubmissionSource.FORMSTACK, **fields)

    def test_the_imported_record_gets_our_id_and_keeps_what_we_do_not_have(self):
        contact = self.org.add("Contact", Email="fixed-by-hand@example.com")
        record_id = self.imported(Technical_Level__c="10+ years", Contact__c=contact)
        project = self.formstack()

        self.sync(project=project)

        record = self.org.only(PROJECT)
        self.assertEqual((record["Id"], record["Sefaria_Project_ID__c"]), (record_id, str(project.id)))
        self.assertEqual((record["Technical_Level__c"], record["Contact__c"]), ("10+ years", contact))

    def test_a_different_name_is_not_adopted(self):
        self.imported("Another project")

        self.sync(project=self.formstack())

        self.assertEqual(len(self.org.records[PROJECT]), 2)

    def test_two_matches_are_not_guessed_between(self):
        self.imported()
        self.imported()

        with self.assertRaises(SalesforceError):
            self.sync(project=self.formstack())

        self.assertEqual(self.org.writes, [])

    def test_one_record_goes_to_the_older_of_two_equal_submissions(self):
        record_id = self.imported()
        older, newer = self.formstack(), self.formstack()

        self.sync(project=newer)
        self.sync(project=older)

        self.assertEqual(self.org.records[PROJECT][record_id]["Sefaria_Project_ID__c"], str(older.id))
        self.assertEqual(len(self.org.records[PROJECT]), 2)

    def test_a_crash_after_the_create_does_not_make_a_second_record(self):
        project = self.formstack()
        self.sync(project=project)
        SalesforceSync.objects.all().delete()

        self.sync(project=project)

        self.org.only(PROJECT)


class AccountDeletionTest(SalesforceTestCase):
    def test_projects_become_deleted_and_the_contact_loses_its_key(self):
        user = self.developer(developerNews=True)
        project = self.project(user)
        self.key(project)
        self.sync(user)
        contact = self.contact_of(user)
        self.assertIs(contact["Has_API_Key__c"], True)
        user_id = user.id
        with mock.patch.object(salesforce_queue, "_send") as send, self.captureOnCommitCallbacks(execute=True):
            user.delete()
        self.profiles.clear()
        ((user_ids, project_ids, countdown),) = [call.args for call in send.call_args_list]
        self.assertEqual((user_ids, project_ids), ([user_id], [project.id]))
        self.assertGreater(countdown, 0)

        tasks.sync_to_salesforce.run(user_ids, project_ids)

        self.assertIs(contact["Has_API_Key__c"], False)
        self.assertEqual(contact["Technology_Developer_Updates_Status__c"], "Subscribed")
        self.assertEqual(self.org.only(PROJECT)["Listing_Status__c"], "Deleted")
        self.assertEqual(self.reports, [])


class ClientTest(SalesforceTestCase):
    def test_an_expired_login_is_renewed_once(self):
        client = SalesforceClient()
        client.describe("Contact")
        self.org.failures = [error(401, "INVALID_SESSION_ID")]
        self.assertIsNone(client.get("Contact", "x", ["Id"]))
        self.assertEqual(self.org.logins, 2)

        self.org.failures = [error(401, "INVALID_SESSION_ID")] * 2
        with self.assertRaises(SalesforceError) as raised:
            client.get("Contact", "x", ["Id"])
        self.assertTrue(raised.exception.stop)

    def test_outages_are_retried_and_refusals_are_not(self):
        client = SalesforceClient()
        self.org.failures = [
            error(503, "SERVER_UNAVAILABLE"),
            requests.Timeout(),
            response(429, headers={"Retry-After": "7"}),
        ]
        client.describe("Contact")
        self.assertEqual([c.args[0] for c in time.sleep.call_args_list], [2, 4, 7])

        self.org.calls.clear()
        self.org.failures = [error(400, "INVALID_EMAIL_ADDRESS", "Email__c")]
        with self.assertRaises(SalesforceError) as raised:
            client.update("Contact", "x", {})
        self.assertEqual(len(self.org.calls), 1)
        self.assertEqual(str(raised.exception), "HTTP 400 INVALID_EMAIL_ADDRESS Email__c")

    def test_the_api_quota_stops_everything(self):
        self.org.failures = [error(403, "REQUEST_LIMIT_EXCEEDED")]
        with self.assertRaises(SalesforceError) as raised:
            SalesforceClient().describe("Contact")
        self.assertTrue(raised.exception.stop)


class CommandTest(SalesforceTestCase):
    def test_the_backfill_sends_everything_once(self):
        user = self.developer()
        self.key(self.project(user))
        self.project(submission_source=SubmissionSource.FORMSTACK, project_name="Old one")

        output, failed = self.run_command()
        self.assertFalse(failed, output)
        self.assertEqual(len(self.org.records[PROJECT]), 2)
        self.org.calls.clear()

        output, failed = self.run_command()
        self.assertFalse(failed, output)
        self.assertEqual(self.org.writes, [])
        self.assertIn("0 sent, 0 failed", output)

    def test_a_dry_run_writes_nothing_anywhere_and_shows_no_personal_data(self):
        user = self.developer(developerNews=True)
        self.key(self.project(user))

        with override_settings(SALESFORCE_DEVELOPER_SYNC_ENABLED=False):
            output, failed = self.run_command("--dry-run")

        self.assertFalse(failed, output)
        self.assertEqual(self.org.writes, [])
        self.assertFalse(SalesforceSync.objects.exists())
        self.assertIn(f"create {PROJECT}: 1", output)
        self.assertIn("Contact.Technology_Developer_Updates__c: 1", output)
        for value in ("Tova", "example.com", "Daf Portal"):
            self.assertNotIn(value, output)

    def test_one_failure_is_reported_once_and_does_not_stop_the_rest(self):
        ambiguous = self.developer("twice@example.com")
        for _ in range(2):
            self.org.add(APP_USER, Sefaria_App_Email__c="twice@example.com")
        fine = self.developer("fine@example.com")

        output, failed = self.run_command()

        self.assertTrue(failed)
        self.assertIs(self.contact_of(fine)["Has_API_Key__c"], False)
        self.assertIn(f"account {ambiguous.id}: 2 app users", output)
        self.assertNotIn("twice@example.com", output)
        self.assertEqual(self.reports, ["A Salesforce sync run had failures"])

        self.org.records[APP_USER].popitem()
        self.org.records[APP_USER] = {
            k: v for k, v in self.org.records[APP_USER].items() if v.get("Sefaria_App_User_Id__c")
        }
        output, failed = self.run_command("--retry-failed")
        self.assertFalse(failed, output)
        self.assertIn("1 account(s) and 0 other", output)

    def test_the_run_stops_when_salesforce_is_down(self):
        for i in range(8):
            self.project(project_name=f"P{i}")
        self.org.failures = [error(503, "SERVER_UNAVAILABLE")] * 100

        output, failed = self.run_command()

        self.assertTrue(failed)
        self.assertIn("Checked 5 of 8", output)
        self.assertEqual(len(self.reports), 1)

    def test_a_run_that_cannot_start_is_reported(self):
        with (
            mock.patch.object(salesforce_sync, "all_targets", side_effect=RuntimeError("owner@example.com")),
            self.assertRaises(RuntimeError),
        ):
            call_command(COMMAND, stdout=StringIO())

        self.assertEqual(self.reports, ["The Salesforce sync run could not start"])

    def test_limit_and_single_targets(self):
        projects = [self.project(project_name=f"P{i}") for i in range(3)]
        self.run_command("--limit", "1")
        self.assertEqual(len(self.org.records[PROJECT]), 1)
        self.run_command("--limit", "1")
        self.assertEqual(len(self.org.records[PROJECT]), 2)
        self.run_command("--project", str(projects[2].id))
        self.assertEqual(len(self.org.records[PROJECT]), 3)

    def test_off_means_nothing_happens(self):
        self.project()
        for off in ({"SALESFORCE_DEVELOPER_SYNC_ENABLED": False}, {"CRM_TYPE": "NONE"}):
            with self.subTest(off), override_settings(**off):
                output, failed = self.run_command()
                self.assertFalse(failed)
                self.assertIn("is off", output)
                tasks.sync_to_salesforce.run([], [1])
        self.assertEqual((self.org.calls, self.org.logins), ([], 0))


class TaskTest(SalesforceTestCase):
    def test_an_outage_is_retried_with_backoff_and_reported_only_at_the_end(self):
        project = self.project()
        task = tasks.sync_to_salesforce
        with mock.patch.object(task, "retry", return_value=RuntimeError("retry")) as retry:
            self.org.failures = [error(503, "SERVER_UNAVAILABLE")]
            with self.assertRaises(RuntimeError):
                task.run([], [project.id])
            retry.assert_called_once_with(countdown=60)
            self.assertEqual(self.reports, [])

            task.push_request(retries=tasks.MAX_RETRIES)
            self.addCleanup(task.pop_request)
            self.org.failures = [error(503, "SERVER_UNAVAILABLE")]
            task.run([], [project.id])
            retry.assert_called_once()
        self.assertEqual(self.reports, ["A Salesforce sync task failed"])

    def test_a_refusal_is_reported_at_once_without_personal_data_in_the_log(self):
        project = self.project()
        self.org.objects[PROJECT].pop("Email__c")

        with self.assertLogs("powered_by.tasks", logging.ERROR) as logs:
            tasks.sync_to_salesforce.run([], [project.id])

        self.assertIn(f"project {project.id} failed: HTTP 400 INVALID_FIELD Email__c", logs.output[0])
        self.assertNotIn("example.com", "".join(logs.output))
        self.assertEqual(len(self.reports), 1)


@override_settings(**SETTINGS)
class QueueTest(TestCase):
    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("sfqueue")
        purge_test_profiles(self.user)
        self.addCleanup(purge_test_profiles, self.user)

    def queued(self, action):
        with mock.patch.object(salesforce_queue, "_send") as send, self.captureOnCommitCallbacks(execute=True):
            result = action()
        return result, [call.args[:2] for call in send.call_args_list]

    def test_each_change_in_developer_settings_queues_the_account_once(self):
        profile = {"developerName": "Tova", "termsAccepted": True}
        fields = {"name": "Daf", "visibility": "public", "websiteUrl": "https://daf.example.org"}
        expected = [([self.user.id], [])]

        self.assertEqual(self.queued(lambda: developer.save_profile(self.user, profile))[1], expected)
        project, queued = self.queued(lambda: developer.create_project(self.user, fields))
        self.assertEqual(queued, expected)
        key, queued = self.queued(lambda: developer.create_key(self.user, project.id, "Laptop"))
        self.assertEqual(queued, expected)
        for action in (
            lambda: developer.update_project(self.user, project.id, fields),
            lambda: developer.revoke_key(self.user, key.id),
            lambda: developer.delete_project(self.user, project.id),
        ):
            self.assertEqual(self.queued(action)[1], expected)

    def test_nothing_is_queued_with_the_switch_off_or_without_celery(self):
        for off in ({"SALESFORCE_DEVELOPER_SYNC_ENABLED": False}, {"CRM_TYPE": "NONE"}, {"CELERY_ENABLED": False}):
            with self.subTest(off), override_settings(**off):
                self.assertEqual(self.queued(lambda: salesforce_queue.queue_salesforce_sync([1]))[1], [])

    def test_a_broker_failure_never_reaches_the_request(self):
        with (
            mock.patch.object(tasks.sync_to_salesforce, "apply_async", side_effect=OSError("redis is down")),
            self.assertLogs("powered_by.salesforce_queue", logging.ERROR),
            self.captureOnCommitCallbacks(execute=True),
        ):
            salesforce_queue.queue_salesforce_sync(user_ids=[1])

    def test_the_admin_queues_what_staff_change(self):
        staff = create_test_user("sfadmin", superuser=True)
        self.addCleanup(purge_test_profiles, staff)
        self.client.force_login(staff)
        project = Project.objects.create(
            submission_source=SubmissionSource.FORMSTACK,
            project_name="Daf",
            sefaria_tools_used=["Sefaria API"],
            tags=["Daf"],
        )
        api_project = ApiProject.objects.create(profile=project, owner=self.user)
        account_and_project = [([self.user.id], [project.id])]

        def save(url):
            return self.client.post(url, form_data(self.client.get(url).content.decode()))

        for action, expected in (
            (lambda: save(admin_url("change", project.id)), [([], [project.id])]),
            (lambda: save(admin_url("change", api_project.id, model="apiproject")), account_and_project),
            (
                lambda: self.client.post(
                    admin_url("changelist", model="apiproject"),
                    {"action": "soft_delete_and_revoke_keys", "_selected_action": [api_project.id]},
                ),
                account_and_project,
            ),
        ):
            answer, queued = self.queued(action)
            self.assertEqual((answer.status_code, queued), (302, expected))

        api_project.delete()
        url = admin_url("delete", project.id)
        self.assertEqual(self.queued(lambda: self.client.post(url, {"post": "yes"}))[1], [([], [project.id])])


@pytest.mark.parametrize("already_started", [False, True])
def test_the_sentry_report_always_arrives_with_ids_only(settings, already_started):
    """Workers and commands don't start Sentry, so the report brings its own client; one already started is used."""
    import sentry_sdk

    from sefaria.settings_utils import init_sentry

    settings.SENTRY_DSN = "https://public@sentry.example.invalid/1"
    events = []

    class Transport(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope):
            events.extend(item.payload.json for item in envelope.items if item.type == "event")

    real_client = sentry_sdk.Client

    def client(*args, **kwargs):
        return real_client(*args, **{**kwargs, "transport": Transport})

    failures = [("account", 7, "HTTP 400 X"), ("account", 8, "HTTP 400 X"), ("project", 9, "KeyError at a.py:1")]
    with sentry_sdk.isolation_scope(), sentry_sdk.new_scope() as scope:
        if already_started:
            with mock.patch("sefaria.settings_utils.remoteConfigCache.get", return_value={"sample_rate": 0.0}):
                init_sentry(settings.SENTRY_DSN, "test", "test")
            started = sentry_sdk.get_client()
            started.transport = Transport()
            scope.set_client(started)
        sentry_sdk.add_breadcrumb(message="owner@example.com")
        try:
            owner_email = "owner@example.com"
            raise ValueError(owner_email)
        except ValueError:
            with mock.patch.object(salesforce_report.sentry_sdk, "Client", client):
                salesforce_report.report_failures("A Salesforce sync run had failures", failures)
        if already_started:
            started.close()
            sentry_sdk.get_global_scope().set_client(None)

    (event,) = events
    context = event["contexts"]["salesforce_sync"]
    assert (context["failed"], context["failed_accounts"], context["failed_projects"]) == (3, "7, 8", "9")
    assert event["tags"]["always_report"] == "true"
    assert "example.com" not in json.dumps({k: v for k, v in event.items() if k != "sdk"})
