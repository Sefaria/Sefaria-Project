"""
POST /api/experiments/<slug>/enter, /exit and /feedback (experiments/views.py, experiments/store.py), and the catalogue's
`enrolled` flag. Unmarked: the Mongo collections are mongomock's, emptied before each test.
"""

import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.utils import timezone

from experiments import live, store
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment, set_experiments_switch
from sefaria.system.database import db

CSRF = "a" * 32  # a CSRF secret, as the csrftoken cookie carries it; sent back in X-CSRFToken
# CI and local settings configure a DummyCache; the rate limit needs a real one
LOCMEM = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "experiments-routes-test"},
    "shared": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "experiments-routes-test-shared",
    },
}


def url(slug, action):
    return f"/api/experiments/{slug}/{action}"


class RoutesTestBase(TestCase):
    def setUp(self):
        live.clear()
        self.addCleanup(live.clear)
        Experiment.objects.all().delete()
        set_experiments_switch(False)
        for name in (store.ENROLLMENTS, store.FEEDBACK):
            db[name].delete_many({})
            self.addCleanup(db[name].delete_many, {})
        reader_off = patch("sefaria.helper.reader_choice.next_disabled", return_value=False)
        self.reader_off = reader_off.start()
        self.addCleanup(reader_off.stop)
        make_experiment(slug="live_one", status=Status.LIVE)
        make_experiment(slug="a_draft", status=Status.DRAFT)
        make_experiment(slug="a_paused", status=Status.PAUSED)
        self.user = User.objects.create_user(username="user1@example.com", email="user1@example.com", password="pw")
        self.staff = User.objects.create_user(
            username="staff1@example.com", email="staff1@example.com", password="pw", is_staff=True
        )

    def client_for(self, user=None, csrf=True):
        client = Client(enforce_csrf_checks=True)
        if user is not None:
            client.force_login(user)
        if csrf:
            client.cookies["csrftoken"] = CSRF
        return client

    def post(self, client, path, body=None, csrf=True, **extra):
        headers = {"HTTP_X_CSRFTOKEN": CSRF} if csrf else {}
        data = "" if body is None else (body if isinstance(body, str) else json.dumps(body))
        return client.post(path, data, content_type="application/json", **headers, **extra)

    def enrolment(self, user, slug="live_one"):
        return db[store.ENROLLMENTS].find_one({"uid": user.id, "slug": slug})

    def feedback_rows(self, slug="live_one"):
        return list(db[store.FEEDBACK].find({"slug": slug}, {"_id": 0}))


class EnterTest(RoutesTestBase):
    def test_enter_creates_the_enrolment(self):
        res = self.post(self.client_for(self.user), url("live_one", "enter"))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"enrolled": True})
        row = self.enrolment(self.user)
        self.assertEqual(row["days_entered"], [timezone.now().date().isoformat()])
        self.assertEqual(row["exits"], 0)
        self.assertEqual(row["first_entered"], row["last_entered"])

    def test_entering_twice_the_same_day_adds_the_day_once_and_moves_last_entered(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        first = self.enrolment(self.user)
        self.post(client, url("live_one", "enter"))
        row = self.enrolment(self.user)
        self.assertEqual(db[store.ENROLLMENTS].count_documents({"uid": self.user.id, "slug": "live_one"}), 1)
        self.assertEqual(len(row["days_entered"]), 1)
        self.assertEqual(row["first_entered"], first["first_entered"])
        self.assertGreaterEqual(row["last_entered"], first["last_entered"])

    def test_a_later_day_is_added(self):
        now = timezone.now()
        store.record_entry(self.user.id, "live_one", now - timedelta(days=2))
        store.record_entry(self.user.id, "live_one", now)
        store.record_entry(self.user.id, "live_one", now)
        row = self.enrolment(self.user)
        self.assertEqual(row["days_entered"], [(now - timedelta(days=2)).date().isoformat(), now.date().isoformat()])

    def test_signed_out_is_401(self):
        res = self.post(self.client_for(), url("live_one", "enter"))
        self.assertEqual((res.status_code, res.json()), (401, {"error": "signin_required"}))
        self.assertEqual(db[store.ENROLLMENTS].count_documents({}), 0)

    def test_csrf_is_enforced(self):
        res = self.post(self.client_for(self.user, csrf=False), url("live_one", "enter"), csrf=False)
        self.assertEqual(res.status_code, 403)
        self.assertIsNone(self.enrolment(self.user))

    def test_unknown_and_malformed_slugs_are_404(self):
        client = self.client_for(self.user)
        for slug in ("no_such_one", "Bad-Slug"):
            res = self.post(client, url(slug, "enter"))
            self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))

    def test_refusals_carry_the_may_enter_reason(self):
        client = self.client_for(self.user)
        res = self.post(client, url("a_paused", "enter"))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "not_live"}))
        set_experiments_switch(True)
        res = self.post(client, url("live_one", "enter"))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "experiments_off"}))
        self.reader_off.return_value = True
        res = self.post(client, url("live_one", "enter"))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "reader_off"}))
        self.assertEqual(db[store.ENROLLMENTS].count_documents({}), 0)

    def test_a_draft_is_an_unknown_slug_for_anyone_but_staff(self):
        # every write route answers a draft as it answers a slug that does not exist, so a draft's slug cannot be probed
        for client in (self.client_for(self.user), self.client_for()):
            for action, body in (("enter", None), ("exit", {"text": "hi"}), ("feedback", {"text": "hi"})):
                draft = self.post(client, url("a_draft", action), body)
                unknown = self.post(client, url("no_such_one", action), body)
                self.assertEqual((draft.status_code, draft.json()), (unknown.status_code, unknown.json()), action)
        self.assertEqual(db[store.ENROLLMENTS].count_documents({}), 0)
        self.assertEqual(self.feedback_rows("a_draft"), [])
        staff = self.client_for(self.staff)
        self.assertEqual(self.post(staff, url("a_draft", "exit"), {"text": "hi"}).status_code, 200)
        self.assertEqual(self.post(staff, url("a_draft", "feedback"), {"text": "hi"}).status_code, 201)

    def test_staff_may_enter_a_draft(self):
        res = self.post(self.client_for(self.staff), url("a_draft", "enter"))
        self.assertEqual(res.status_code, 200)
        self.assertIsNotNone(self.enrolment(self.staff, "a_draft"))

    def test_get_is_refused(self):
        self.assertEqual(self.client_for(self.user).get(url("live_one", "enter")).status_code, 405)


class ExitTest(RoutesTestBase):
    def test_exit_counts_on_the_enrolment(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        res = self.post(client, url("live_one", "exit"))
        self.assertEqual((res.status_code, res.json()), (200, {"ok": True}))
        self.post(client, url("live_one", "exit"))
        self.assertEqual(self.enrolment(self.user)["exits"], 2)
        self.assertEqual(self.feedback_rows(), [])

    def test_exit_without_an_enrolment_creates_nothing(self):
        res = self.post(self.client_for(self.user), url("live_one", "exit"))
        self.assertEqual(res.status_code, 200)
        self.assertIsNone(self.enrolment(self.user))

    def test_exit_succeeds_on_a_paused_experiment_and_with_the_switches_on(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        Experiment.objects.filter(slug="live_one").update(status=Status.PAUSED)
        live.clear()
        set_experiments_switch(True)
        self.reader_off.return_value = True
        res = self.post(client, url("live_one", "exit"), {"rating": -1})
        self.assertEqual((res.status_code, res.json()), (200, {"ok": True}))
        self.assertEqual(self.enrolment(self.user)["exits"], 1)
        self.assertEqual(len(self.feedback_rows()), 1)

    def test_exit_with_rating_and_text_stores_feedback(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        res = self.post(client, url("live_one", "exit"), {"rating": 1, "text": "  Lovely  ", "path": "/Genesis.1"})
        self.assertEqual(res.status_code, 200)
        [row] = self.feedback_rows()
        self.assertEqual(
            {k: row[k] for k in ("slug", "uid", "rating", "text", "path")},
            {"slug": "live_one", "uid": self.user.id, "rating": 1, "text": "Lovely", "path": "/Genesis.1"},
        )
        self.assertIsNotNone(row["created"])

    def test_a_rating_is_kept_only_from_an_enrolled_user(self):
        client = self.client_for(self.user)
        res = self.post(client, url("live_one", "exit"), {"rating": 1, "text": "Hmm"})
        self.assertEqual(res.status_code, 200)
        self.post(client, url("live_one", "exit"), {"rating": -1})
        [row] = self.feedback_rows()
        self.assertEqual((row["rating"], row["text"]), (None, "Hmm"))

    def test_exit_with_an_empty_rating_and_text_stores_no_feedback(self):
        res = self.post(self.client_for(self.user), url("live_one", "exit"), {"rating": None, "text": "  "})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.feedback_rows(), [])

    def test_exit_with_a_bad_body_is_400_and_counts_nothing(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        for body in (
            "not json",
            "[1]",
            {"rating": 2},
            {"rating": True},
            {"rating": "1"},
            {"text": 5},
            {"text": "x" * 2001},
            {"text": "hi", "path": "https://evil.example/"},
            {"text": "hi", "path": "//evil.example"},
            {"text": "hi", "path": "/" + "a" * 500},
        ):
            res = self.post(client, url("live_one", "exit"), body)
            self.assertEqual((res.status_code, res.json()), (400, {"error": "bad_request"}), body)
        self.assertEqual(self.enrolment(self.user)["exits"], 0)
        self.assertEqual(self.feedback_rows(), [])

    def test_exit_text_of_exactly_2000_is_accepted(self):
        res = self.post(self.client_for(self.user), url("live_one", "exit"), {"text": "x" * 2000})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(self.feedback_rows()[0]["text"]), 2000)

    def test_exit_signed_out_is_401_and_unknown_is_404(self):
        res = self.post(self.client_for(), url("live_one", "exit"))
        self.assertEqual((res.status_code, res.json()), (401, {"error": "signin_required"}))
        res = self.post(self.client_for(self.user), url("nope_none", "exit"))
        self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))

    def test_exit_csrf_is_enforced(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        res = self.post(self.client_for(self.user, csrf=False), url("live_one", "exit"), csrf=False)
        self.assertEqual(res.status_code, 403)
        self.assertEqual(self.enrolment(self.user)["exits"], 0)

    def test_an_oversized_body_is_413(self):
        res = self.post(self.client_for(self.user), url("live_one", "exit"), {"text": "x" * (17 * 1024)})
        self.assertEqual((res.status_code, res.json()), (413, {"error": "too_large"}))


@override_settings(CACHES=LOCMEM, EXPERIMENTS_FEEDBACK_RATE_LIMIT=3, ORIGIN_LOCKED_TO_CLOUDFLARE=False)
class FeedbackTest(RoutesTestBase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)

    def test_signed_out_feedback_is_stored_without_a_uid(self):
        res = self.post(self.client_for(), url("live_one", "feedback"), {"text": "Nice", "path": "/Genesis.1"})
        self.assertEqual((res.status_code, res.json()), (201, {"ok": True}))
        [row] = self.feedback_rows()
        self.assertEqual(
            {k: row[k] for k in ("slug", "uid", "rating", "text", "path")},
            {"slug": "live_one", "uid": None, "rating": None, "text": "Nice", "path": "/Genesis.1"},
        )

    def test_signed_in_feedback_carries_the_uid_and_rating(self):
        res = self.post(self.client_for(self.user), url("live_one", "feedback"), {"text": "Good", "rating": 1})
        self.assertEqual(res.status_code, 201)
        [row] = self.feedback_rows()
        self.assertEqual((row["uid"], row["rating"], row["path"]), (self.user.id, 1, ""))

    def test_feedback_on_a_paused_experiment_is_accepted(self):
        res = self.post(self.client_for(), url("a_paused", "feedback"), {"text": "Bring it back"})
        self.assertEqual(res.status_code, 201)
        self.assertEqual(len(self.feedback_rows("a_paused")), 1)

    def test_text_is_required(self):
        client = self.client_for()
        for body in (
            {},
            {"text": ""},
            {"text": "   "},
            {"rating": 1},
            {"text": "x" * 2001},
            {"text": "ok", "rating": 0},
        ):
            res = self.post(client, url("live_one", "feedback"), body)
            self.assertEqual((res.status_code, res.json()), (400, {"error": "bad_request"}), body)
        self.assertEqual(self.feedback_rows(), [])

    def test_unknown_slug_is_404(self):
        res = self.post(self.client_for(), url("nope_none", "feedback"), {"text": "hi"})
        self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))

    def test_csrf_is_enforced_signed_out_and_in(self):
        for user in (None, self.user):
            res = self.post(self.client_for(user, csrf=False), url("live_one", "feedback"), {"text": "hi"}, csrf=False)
            self.assertEqual(res.status_code, 403)
        self.assertEqual(self.feedback_rows(), [])

    def test_rate_limited_per_client_address(self):
        addr = {"REMOTE_ADDR": "198.51.100.1"}
        for _ in range(3):
            res = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, **addr)
            self.assertEqual(res.status_code, 201)
        res = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, **addr)
        self.assertEqual((res.status_code, res.json()), (429, {"error": "rate_limited"}))
        self.assertEqual(res["Retry-After"], "3600")
        self.assertEqual(len(self.feedback_rows()), 3)
        # another address is not affected
        other = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="198.51.100.2")
        self.assertEqual(other.status_code, 201)

    def test_signed_in_is_limited_per_user_across_addresses(self):
        client = self.client_for(self.user)
        for i in range(3):
            res = self.post(client, url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR=f"198.51.100.{10 + i}")
            self.assertEqual(res.status_code, 201)
        res = self.post(client, url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="198.51.100.99")
        self.assertEqual(res.status_code, 429)
        self.assertEqual(len(self.feedback_rows()), 3)

    def test_signed_in_readers_behind_one_address_are_not_capped_together(self):
        office = {"REMOTE_ADDR": "198.51.100.7"}
        for user in (self.user, self.staff):
            for _ in range(3):
                res = self.post(self.client_for(user), url("live_one", "feedback"), {"text": "hi"}, **office)
                self.assertEqual(res.status_code, 201)
        # and the address is not used up for a signed-out visitor either
        self.assertEqual(
            self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, **office).status_code, 201
        )

    def test_signed_out_is_limited_per_session_across_addresses(self):
        client = self.client_for()
        session = client.session  # a signed-out visitor with a session (the cookie is set on the client)
        session["seen"] = True
        session.save()
        for i in range(3):
            res = self.post(client, url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR=f"198.51.100.{20 + i}")
            self.assertEqual(res.status_code, 201)
        res = self.post(client, url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="198.51.100.98")
        self.assertEqual(res.status_code, 429)

    def test_ipv6_is_limited_per_64(self):
        for host in ("2001:db8:1:2::1", "2001:db8:1:2::2", "2001:db8:1:2:ffff::9"):
            res = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR=host)
            self.assertEqual(res.status_code, 201)
        res = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="2001:db8:1:2::3")
        self.assertEqual(res.status_code, 429)
        other = self.post(self.client_for(), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="2001:db8:1:3::1")
        self.assertEqual(other.status_code, 201)

    @override_settings(EXPERIMENTS_FEEDBACK_RATE_LIMIT_GLOBAL=5)
    def test_a_global_cap_bounds_every_visitor_together(self):
        for i in range(5):
            res = self.post(
                self.client_for(), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR=f"203.0.113.{i}"
            )
            self.assertEqual(res.status_code, 201)
        res = self.post(
            self.client_for(self.user), url("live_one", "feedback"), {"text": "hi"}, REMOTE_ADDR="203.0.113.50"
        )
        self.assertEqual((res.status_code, res.json()), (429, {"error": "rate_limited"}))
        self.assertEqual(len(self.feedback_rows()), 5)

    def test_exit_feedback_shares_the_limit_and_still_counts_the_exit(self):
        client = self.client_for(self.user)
        self.post(client, url("live_one", "enter"))
        for _ in range(3):
            self.assertEqual(self.post(client, url("live_one", "feedback"), {"text": "hi"}).status_code, 201)
        res = self.post(client, url("live_one", "exit"), {"rating": 1, "text": "bye"})
        self.assertEqual((res.status_code, res.json()), (429, {"error": "rate_limited"}))
        self.assertEqual(self.enrolment(self.user)["exits"], 1)
        self.assertEqual(len(self.feedback_rows()), 3)
        # an exit with nothing to store is never limited
        self.assertEqual(self.post(client, url("live_one", "exit")).status_code, 200)


class CatalogueEnrolledTest(RoutesTestBase):
    def items(self, user=None, **params):
        res = self.client_for(user).get("/api/experiments", params)
        self.assertEqual(res.status_code, 200)
        return {i["slug"]: i for i in res.json()["experiments"]}

    def test_enrolled_reflects_the_viewers_enrolments(self):
        make_experiment(slug="live_two", status=Status.LIVE)
        self.post(self.client_for(self.user), url("live_one", "enter"))
        store.record_entry(self.staff.id, "live_two", timezone.now())  # someone else's
        items = self.items(self.user)
        self.assertTrue(items["live_one"]["enrolled"])
        self.assertFalse(items["live_two"]["enrolled"])
        self.assertFalse(items["live_one"]["voted"])
        self.assertIsNone(items["live_one"]["stats"])

    def test_enrolled_on_the_short_item_for_a_paused_one(self):
        store.record_entry(self.user.id, "a_paused", timezone.now())
        item = self.items(self.user, slug="a_paused")["a_paused"]
        self.assertFalse(item["listed"])
        self.assertTrue(item["enrolled"])

    def test_signed_out_is_never_enrolled_and_makes_no_query(self):
        with patch.object(store, "enrolled_slugs") as lookup:
            items = self.items()
        lookup.assert_not_called()
        self.assertFalse(items["live_one"]["enrolled"])

    def test_one_query_for_all_slugs(self):
        make_experiment(slug="live_two", status=Status.LIVE)
        with patch.object(store, "enrolled_slugs", return_value={"live_two"}) as lookup:
            items = self.items(self.user)
        lookup.assert_called_once()
        self.assertEqual(set(lookup.call_args.args[1]), {"live_one", "live_two"})
        self.assertTrue(items["live_two"]["enrolled"])

    def test_a_mongo_failure_leaves_the_catalogue_answering(self):
        from pymongo.errors import ServerSelectionTimeoutError

        with patch.object(store, "enrolled_slugs", side_effect=ServerSelectionTimeoutError("down")):
            items = self.items(self.user)
        self.assertFalse(items["live_one"]["enrolled"])


def test_the_indexes_are_registered():
    from sefaria.system import database

    specs = database.ensure_indices(dry_run=True)
    enrolments = [(args, kwargs) for col, args, kwargs in specs if col == store.ENROLLMENTS]
    assert ([[("uid", 1), ("slug", 1)]], {"unique": True}) in enrolments
    assert ("experiment_feedback", ["slug"], {}) in specs


def test_page_linked_follows_the_deployment_and_the_reader_switch():
    from experiments import access

    with patch("sefaria.helper.reader_choice.next_disabled", return_value=False):
        with override_settings(READER_OPTIN=True):
            assert access.page_linked() is True
        with override_settings(READER_OPTIN=False):
            assert access.page_linked() is False
    with patch("sefaria.helper.reader_choice.next_disabled", return_value=True), override_settings(READER_OPTIN=True):
        assert access.page_linked() is False
