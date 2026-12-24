import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from reader.conftest import create_test_user, purge_test_profiles
from reader.models import UserExperimentSettings, _set_user_experiments
from reader.views import USER_EDITABLE_PROFILE_FIELDS
from sefaria.model.user_profile import UserProfile
from sefaria.system.database import db

# Written out here, not read from the view, so that dropping a field from the view's list fails a test.
# `experiments` and the name fields are stored elsewhere and have their own checks.
EDITABLE_PROFILE_FIELDS = {
    "bio": "About me",
    "position": "Teacher",
    "organization": "A School",
    "website": "https://example.com/me",
    "location": "Jerusalem",
    "public_email": "public@example.com",
    "youtube": "my-channel",
    "facebook": "https://facebook.com/me",
    "twitter": "my_handle",
    "linkedin": "https://linkedin.com/in/me",
    "jewish_education": ["Day school"],
    "settings": {"interface_language": "hebrew"},
    "version_preferences_by_corpus": {"Tanakh": {"en": "A Translation"}},
}


class ProfileApiAllowedFieldsTest(TestCase):
    """
    UserProfile.update copies every key it is given onto the object, so /api/profile must pass it
    only the fields a user may edit. Anything else, `id` above all, would let one account act on another.
    """

    databases = "__all__"

    def setUp(self):
        self.user = create_test_user("allowed-fields")
        self.other = create_test_user("allowed-fields-other")
        self.purge()
        User.objects.filter(id=self.user.id).update(first_name="Caller", last_name="Person")
        User.objects.filter(id=self.other.id).update(first_name="Other", last_name="Person")
        # Creates the stored profiles, with their default values.
        UserProfile(id=self.user.id)
        UserProfile(id=self.other.id)

    def tearDown(self):
        self.purge()

    def purge(self):
        purge_test_profiles(self.user, self.other)
        db.user_history.delete_many({"uid": {"$in": [self.user.id, self.other.id]}})

    def stored_profile(self, user=None):
        return db.profiles.find_one({"id": (user or self.user).id}) or {}

    def post_body(self, body):
        self.client.force_login(self.user)
        return self.client.post("/api/profile", {"json": body})

    def post_profile(self, payload):
        return self.post_body(json.dumps(payload))

    def seed_history(self, user):
        db.user_history.insert_one({"uid": user.id, "ref": "Genesis 1", "saved": False, "last_place": False})

    def history_count(self, user):
        return db.user_history.count_documents({"uid": user.id})

    def test_posting_another_users_id_does_not_rename_them(self):
        own_doc_id = self.stored_profile()["_id"]

        self.post_profile({"id": self.other.id, "first_name": "Renamed"})

        self.assertEqual(User.objects.get(id=self.other.id).first_name, "Other")
        self.assertEqual(User.objects.get(id=self.user.id).first_name, "Renamed")
        self.assertEqual(self.stored_profile()["_id"], own_doc_id)
        self.assertEqual(db.profiles.count_documents({"id": self.other.id}), 1)

    def test_posting_another_users_id_does_not_delete_their_history(self):
        self.seed_history(self.user)
        self.seed_history(self.other)

        self.post_profile({"id": self.other.id, "settings": {"reading_history": False}})

        self.assertEqual(self.history_count(self.other), 1)
        self.assertEqual(self.history_count(self.user), 0)

    def test_internal_names_are_neither_stored_nor_acted_on(self):
        forged = {
            "_id": "forged-doc-id",
            "_name_updated": True,
            "_process_remove_history": True,
            "email": "not-an-email",
            "sf_app_user_id": "forged",
            "gauth_token": {"token": "forged"},
            "nationbuilder_id": 999,
        }
        for name, value in forged.items():
            with self.subTest(name=name):
                db.profiles.update_one({"id": self.user.id}, {"$set": {"position": ""}})
                db.user_history.delete_many({"uid": self.user.id})
                self.seed_history(self.user)
                before = self.stored_profile()
                self.client.force_login(self.user)  # logging in saves the User, so do it before watching

                with mock.patch.object(User, "save", autospec=True) as user_save:
                    response = self.client.post(
                        "/api/profile", {"json": json.dumps({name: value, "position": "Teacher"})}
                    )

                after = self.stored_profile()
                self.assertNotIn("error", response.json())
                self.assertEqual(after.get("position"), "Teacher")
                self.assertEqual(after.get("_id"), before.get("_id"))
                self.assertEqual(after.get(name), before.get(name))
                self.assertEqual(db.profiles.count_documents({"id": self.user.id}), 1)
                self.assertEqual(self.history_count(self.user), 1)
                user_save.assert_not_called()

    def test_nothing_else_is_editable(self):
        # Adding a field here is a decision: anyone with an account can then set it to any value.
        self.assertEqual(
            USER_EDITABLE_PROFILE_FIELDS,
            set(EDITABLE_PROFILE_FIELDS) | {"first_name", "last_name", "slug", "experiments"},
        )

    def test_every_editable_field_is_saved(self):
        for field, value in EDITABLE_PROFILE_FIELDS.items():
            with self.subTest(field=field):
                response = self.post_profile({field: value})

                self.assertNotIn("error", response.json())
                stored = self.stored_profile()[field]
                if field == "bio":
                    self.assertIn(value, stored)
                elif isinstance(value, dict):
                    self.assertEqual({key: stored.get(key) for key in value}, value)
                else:
                    self.assertEqual(stored, value)

        for field in ("first_name", "last_name"):
            with self.subTest(field=field):
                self.post_profile({field: "Changed"})

                self.assertEqual(getattr(User.objects.get(id=self.user.id), field), "Changed")

        with self.subTest(field="slug"):
            slug = f"allowed-fields-{self.user.id}"

            self.post_profile({"slug": slug})

            self.assertEqual(self.stored_profile()["slug"], slug)

        with self.subTest(field="experiments"):
            with mock.patch("reader.models.dispatch_chatbot_opt_in_webhook"):
                _set_user_experiments(self.user, True)

                self.post_profile({"experiments": False})

            self.assertIs(self.stored_profile()["experiments"], False)
            UserExperimentSettings.objects.filter(user=self.user).delete()

    def test_dropped_keys_are_logged_by_name_only(self):
        payload = {"gauth_token": "secret-value", "x" * 500: 1, **{f"junk_{i}": i for i in range(100)}}

        with mock.patch("reader.views.logger") as logger:
            self.post_profile(payload)

        logger.warning.assert_called_once()
        message = logger.warning.call_args.args[0]
        self.assertIn("gauth_token", message)
        self.assertIn(str(self.user.id), message)
        self.assertNotIn("secret-value", message)
        self.assertLess(len(message), 1500)

    def test_a_body_that_is_not_an_object_returns_an_error(self):
        for body in ('["id"]', '"id"', "5", "null"):
            with self.subTest(body=body):
                response = self.post_body(body)

                self.assertEqual(response.status_code, 200)
                self.assertIn("error", response.json())
