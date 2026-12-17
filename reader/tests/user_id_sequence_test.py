import unittest

from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase

from sefaria.helper.user_id_sequence import advance_user_id_sequence_past_profiles, set_user_id_sequence_at_least
from sefaria.system.database import db


def _save_sequence():
    if connection.vendor != "postgresql":
        return None
    with connection.cursor() as c:
        c.execute("SELECT last_value, is_called FROM auth_user_id_seq")
        return c.fetchone()


def _restore_sequence(saved):
    # setval is not rolled back with the test transaction, so put the counter back by hand
    if saved:
        with connection.cursor() as c:
            c.execute("SELECT setval('auth_user_id_seq', %s, %s)", list(saved))


class UserIdSequenceTest(TestCase):
    """New user ids stay above the ids of existing Mongo profiles."""

    databases = "__all__"

    def setUp(self):
        self._seq = _save_sequence()
        self.top = 1_000_000
        self.existing = {"id": self.top, "slug": "seq-profile-test", "first_name": "Seq", "last_name": "Test"}
        db.profiles.insert_one(dict(self.existing))

    def tearDown(self):
        try:
            _restore_sequence(self._seq)
        finally:
            self._cleanup()

    def _cleanup(self):
        db.profiles.delete_many({"slug": "seq-profile-test"})

    def _new_user(self, name):
        return User.objects.create_user(username=name, email=name, password="x")

    def test_new_user_id_is_past_existing_profile(self):
        advance_user_id_sequence_past_profiles()
        user = self._new_user("seq-test-a@example.com")
        self.assertGreater(user.id, self.top)

    def test_return_value_and_no_op_when_already_ahead(self):
        self.assertEqual(set_user_id_sequence_at_least(self.top), self.top + 1)
        self.assertIsNone(set_user_id_sequence_at_least(self.top))
        self.assertIsNone(set_user_id_sequence_at_least(self.top - 10))

    @unittest.skipUnless(connection.vendor == "postgresql", "needs setval(.., false)")
    def test_uncalled_sequence_ahead_of_top_is_not_moved_back(self):
        with connection.cursor() as c:
            c.execute("SELECT setval('auth_user_id_seq', %s, false)", [self.top + 700])
        self.assertIsNone(set_user_id_sequence_at_least(self.top))
        self.assertEqual(self._new_user("seq-test-d@example.com").id, self.top + 700)

    def test_sequence_never_moves_backwards(self):
        advance_user_id_sequence_past_profiles()
        set_user_id_sequence_at_least(self.top + 500)
        advance_user_id_sequence_past_profiles()
        self.assertGreater(self._new_user("seq-test-c@example.com").id, self.top + 500)


from io import StringIO
from unittest.mock import patch

from django.core.management import call_command


class AdvanceUserIdSequenceCommandTest(TestCase):
    """The command run at sandbox web start: fixes the sequence, and never raises."""

    databases = "__all__"

    def setUp(self):
        self._seq = _save_sequence()
        self.top = 2_000_000
        db.profiles.insert_one({"id": self.top, "slug": "seq-profile-test-2"})

    def tearDown(self):
        try:
            _restore_sequence(self._seq)
        finally:
            self._cleanup()

    def _cleanup(self):
        db.profiles.delete_many({"slug": "seq-profile-test-2"})

    def test_next_user_id_is_above_existing_profiles(self):
        call_command("advance_user_id_sequence", stdout=StringIO())
        user = User.objects.create_user(username="cmd-test@example.com", email="cmd-test@example.com", password="x")
        self.assertGreater(user.id, self.top)

    def test_failure_is_logged_not_raised(self):
        err = StringIO()
        with patch(
            "reader.management.commands.advance_user_id_sequence.advance_user_id_sequence_past_profiles",
            side_effect=RuntimeError("boom"),
        ):
            call_command("advance_user_id_sequence", stdout=StringIO(), stderr=err)
        self.assertIn("failed", err.getvalue())
