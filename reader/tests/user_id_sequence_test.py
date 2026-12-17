from django.contrib.auth.models import User
from django.test import TestCase

from sefaria.helper.user_id_sequence import advance_user_id_sequence_past_profiles, set_user_id_sequence_at_least
from sefaria.system.database import db


class UserIdSequenceTest(TestCase):
    """New user ids stay above the ids of existing Mongo profiles."""

    databases = "__all__"

    def setUp(self):
        self.top = 1_000_000
        self.existing = {"id": self.top, "slug": "seq-profile-test", "first_name": "Seq", "last_name": "Test"}
        db.profiles.insert_one(dict(self.existing))

    def tearDown(self):
        db.profiles.delete_many({"slug": "seq-profile-test"})

    def _new_user(self, name):
        return User.objects.create_user(username=name, email=name, password="x")

    def test_new_user_id_is_past_existing_profile(self):
        advance_user_id_sequence_past_profiles()
        user = self._new_user("seq-test-a@example.com")
        self.assertGreater(user.id, self.top)

    def test_id_sequence_behind_profiles_can_repeat_an_id(self):
        # With the sequence behind the profiles, the next id equals an id a profile already uses.
        set_user_id_sequence_at_least(self.top - 1)
        user = self._new_user("seq-test-b@example.com")
        self.assertEqual(user.id, self.top)
        self.assertIsNotNone(db.profiles.find_one({"id": user.id}))

    def test_sequence_never_moves_backwards(self):
        advance_user_id_sequence_past_profiles()
        set_user_id_sequence_at_least(self.top + 500)
        advance_user_id_sequence_past_profiles()
        self.assertGreater(self._new_user("seq-test-c@example.com").id, self.top + 500)


from unittest.mock import MagicMock, patch

from sefaria.views import process_register_form


class RegistrationUserIdTest(TestCase):
    """Through process_register_form: the new account gets an id no profile uses."""

    databases = "__all__"

    def setUp(self):
        self.top = 2_000_000
        set_user_id_sequence_at_least(self.top - 1)  # the next id equals the existing profile's id
        db.profiles.insert_one({"id": self.top, "slug": "seq-profile-test-2", "profile_pic_url": "existing.png"})

    def tearDown(self):
        db.profiles.delete_many({"slug": "seq-profile-test-2"})
        db.profiles.delete_many({"id": {"$gte": self.top}})

    @patch("sefaria.views.dispatch_copy_learning_level_from_ac")
    @patch("sefaria.views.import_gravatar")
    @patch("sefaria.views.auth_login")
    @patch("sefaria.views.authenticate")
    @patch("sefaria.views.SefariaNewUserForm")
    def test_registration_uses_an_unused_id(self, form_cls, authenticate, *_):
        form = form_cls.return_value
        form.is_valid.return_value = True
        form.cleaned_data = {"email": "reg-test@example.com", "password1": "x"}
        form.errors = {}
        form.save.side_effect = lambda: User.objects.create_user(
            username="reg-test@example.com", email="reg-test@example.com", password="x"
        )
        authenticate.side_effect = lambda **kw: User.objects.get(email=kw["email"])

        process_register_form(MagicMock(spec=["POST"]))

        user = User.objects.get(email="reg-test@example.com")
        self.assertGreater(user.id, self.top)
        self.assertEqual(db.profiles.find_one({"id": user.id}).get("profile_pic_url", ""), "")
        db.profiles.delete_many({"id": user.id})
