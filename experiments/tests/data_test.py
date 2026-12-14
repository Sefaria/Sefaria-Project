"""
GET /api/experiments/<slug>/data and GET, PUT, DELETE /api/experiments/<slug>/data/<key>. Unmarked: mongomock.
"""

import json

from django.test import override_settings
from django.utils import timezone

from experiments import live, store
from experiments.models import Experiment, Status
from experiments.tests.helpers import make_experiment, set_experiments_switch
from experiments.tests.routes_test import CSRF, LOCMEM
from experiments.tests.votes_test import PhaseTwoBase


def data_url(slug, key=None):
    return f"/api/experiments/{slug}/data" + (f"/{key}" if key is not None else "")


@override_settings(CACHES=LOCMEM)
class DataTest(PhaseTwoBase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache

        cache.clear()
        self.addCleanup(cache.clear)
        make_experiment(slug="saver", status=Status.LIVE, stores_data=True, requires_signin=True)
        make_experiment(slug="saver_draft", status=Status.DRAFT, stores_data=True)
        store.record_entry(self.user.id, "saver", timezone.now())
        self.client_ = self.client_for(self.user)

    def put(self, key, body, client=None, slug="saver", raw=False):
        data = body if raw else json.dumps(body)
        return (client or self.client_).put(
            data_url(slug, key), data, content_type="application/json", HTTP_X_CSRFTOKEN=CSRF
        )

    def get(self, key=None, client=None, slug="saver"):
        return (client or self.client_).get(data_url(slug, key))

    def test_put_get_list_delete(self):
        value = {"notes": ["a", "ב"], "n": 3, "nested": {"x.y": {"$z": None}}}
        res = self.put("progress.v1", {"value": value})
        self.assertEqual((res.status_code, res.json()), (200, {"ok": True}))
        self.put("another", {"value": 7})
        res = self.get("progress.v1")
        self.assertEqual((res.status_code, res.json()), (200, {"value": value}))
        self.assertEqual(self.get().json(), {"keys": ["another", "progress.v1"]})
        res = self.client_.delete(data_url("saver", "another"), HTTP_X_CSRFTOKEN=CSRF)
        self.assertEqual((res.status_code, res.json()), (200, {"ok": True}))
        res = self.client_.delete(data_url("saver", "another"), HTTP_X_CSRFTOKEN=CSRF)
        self.assertEqual((res.status_code, res.json()), (200, {"ok": True}))
        self.assertEqual(self.get().json(), {"keys": ["progress.v1"]})

    def test_put_overwrites(self):
        self.put("k", {"value": 1})
        self.put("k", {"value": [1, 2]})
        self.assertEqual(self.get("k").json(), {"value": [1, 2]})
        self.assertEqual(store.data_count(self.user.id, "saver"), 1)

    def test_null_is_a_value(self):
        self.put("k", {"value": None})
        self.assertEqual((self.get("k").status_code, self.get("k").json()), (200, {"value": None}))

    def test_missing_key_is_404(self):
        res = self.get("nothing")
        self.assertEqual((res.status_code, res.json()), (404, {"error": "not_found"}))

    def test_values_are_per_user(self):
        store.record_entry(self.staff.id, "saver", timezone.now())
        staff = self.client_for(self.staff)
        self.put("k", {"value": "mine"})
        self.assertEqual(self.get("k", client=staff).status_code, 404)
        self.assertEqual(self.get(client=staff).json(), {"keys": []})

    def test_key_regex(self):
        for key in ("a" * 65, "has space", "ü", "semi;colon"):
            res = self.put(key, {"value": 1})
            self.assertEqual((res.status_code, res.json()), (400, {"error": "bad_key"}), key)
        res = self.put("A-z_0.9", {"value": 1})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.put("a" * 64, {"value": 1}).status_code, 200)

    @override_settings(EXPERIMENTS_DATA_MAX_VALUE_BYTES=100)
    def test_value_size_limit(self):
        # serialized compactly: a string of n ASCII characters is n + 2 bytes
        self.assertEqual(self.put("k", {"value": "x" * 98}).status_code, 200)
        res = self.put("k", {"value": "x" * 99})
        self.assertEqual((res.status_code, res.json()), (413, {"error": "too_large"}))
        # multi-byte characters count in UTF-8 bytes
        res = self.put("k", {"value": "א" * 50})
        self.assertEqual(res.status_code, 413)
        self.assertEqual(self.get("k").json(), {"value": "x" * 98})

    def test_default_size_limit_is_64_kb(self):
        res = self.put("k", {"value": "x" * (64 * 1024)})
        self.assertEqual((res.status_code, res.json()), (413, {"error": "too_large"}))
        self.assertEqual(self.put("k", {"value": "x" * (64 * 1024 - 2)}).status_code, 200)

    @override_settings(EXPERIMENTS_DATA_MAX_KEYS=3)
    def test_key_count_limit(self):
        for key in ("a", "b", "c"):
            self.assertEqual(self.put(key, {"value": 1}).status_code, 200)
        res = self.put("d", {"value": 1})
        self.assertEqual((res.status_code, res.json()), (409, {"error": "too_many_keys"}))
        # an existing key can still be rewritten, and deleting one frees a place
        self.assertEqual(self.put("a", {"value": 2}).status_code, 200)
        self.client_.delete(data_url("saver", "a"), HTTP_X_CSRFTOKEN=CSRF)
        self.assertEqual(self.put("d", {"value": 1}).status_code, 200)

    def test_bad_bodies(self):
        for raw in ("", "not json", "[1]", '{"other": 1}', '{"value": NaN}', '{"value": 1e999}'):
            res = self.put("k", raw, raw=True)
            self.assertEqual((res.status_code, res.json()), (400, {"error": "bad_request"}), raw)
        self.assertEqual(self.get().json(), {"keys": []})

    def test_not_enrolled_is_403(self):
        client = self.client_for(self.staff)
        for res in (self.get(client=client), self.get("k", client=client), self.put("k", {"value": 1}, client=client)):
            self.assertEqual((res.status_code, res.json()), (403, {"error": "not_enrolled"}))

    def test_an_experiment_without_stores_data_is_403(self):
        store.record_entry(self.user.id, "live_one", timezone.now())
        res = self.put("k", {"value": 1}, slug="live_one")
        self.assertEqual((res.status_code, res.json()), (403, {"error": "no_data"}))
        self.assertEqual(self.get(slug="live_one").status_code, 403)

    def test_signed_out_is_401_and_unknown_is_404(self):
        anon = self.client_for()
        res = self.put("k", {"value": 1}, client=anon)
        self.assertEqual((res.status_code, res.json()), (401, {"error": "signin_required"}))
        self.assertEqual(self.get(client=anon).status_code, 401)
        res = self.put("k", {"value": 1}, slug="nope_none")
        self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))

    def test_draft_for_staff_only(self):
        # a draft is an unknown slug to anyone but staff, on every data route
        store.record_entry(self.user.id, "saver_draft", timezone.now())
        for res in (
            self.put("k", {"value": 1}, slug="saver_draft"),
            self.get("k", slug="saver_draft"),
            self.get(slug="saver_draft"),
            self.client_.delete(data_url("saver_draft", "k"), HTTP_X_CSRFTOKEN=CSRF),
        ):
            self.assertEqual((res.status_code, res.json()), (404, {"error": "unknown_experiment"}))
        store.record_entry(self.staff.id, "saver_draft", timezone.now())
        res = self.put("k", {"value": 1}, client=self.client_for(self.staff), slug="saver_draft")
        self.assertEqual(res.status_code, 200)

    def test_while_paused_saved_data_can_be_read_and_deleted_but_not_written(self):
        self.put("k", {"value": 1})
        Experiment.objects.filter(slug="saver").update(status=Status.PAUSED)
        live.clear()
        self.assertEqual(self.get("k").json(), {"value": 1})
        self.assertEqual(self.get().json(), {"keys": ["k"]})
        res = self.put("k", {"value": 2})
        self.assertEqual((res.status_code, res.json()), (403, {"error": "not_live"}))
        set_experiments_switch(True)
        self.assertEqual(self.get("k").json(), {"value": 1})
        res = self.client_.delete(data_url("saver", "k"), HTTP_X_CSRFTOKEN=CSRF)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.get().json(), {"keys": []})
        # still only one's own, and only while enrolled
        res = self.get(client=self.client_for(self.staff))
        self.assertEqual((res.status_code, res.json()), (403, {"error": "not_enrolled"}))

    def test_csrf_is_enforced_on_put_and_delete(self):
        client = self.client_for(self.user, csrf=False)
        res = client.put(data_url("saver", "k"), json.dumps({"value": 1}), content_type="application/json")
        self.assertEqual(res.status_code, 403)
        self.put("k", {"value": 1})
        self.assertEqual(client.delete(data_url("saver", "k")).status_code, 403)
        self.assertEqual(self.get("k").status_code, 200)

    @override_settings(EXPERIMENTS_DATA_RATE_LIMIT=2, EXPERIMENTS_DATA_RATE_WINDOW_SECONDS=60)
    def test_put_is_rate_limited_per_user(self):
        self.assertEqual(self.put("a", {"value": 1}).status_code, 200)
        self.assertEqual(self.put("b", {"value": 1}).status_code, 200)
        res = self.put("c", {"value": 1})
        self.assertEqual((res.status_code, res.json()), (429, {"error": "rate_limited"}))
        self.assertEqual(res["Retry-After"], "60")
        # reads are not limited, nor another user
        self.assertEqual(self.get("a").status_code, 200)
        store.record_entry(self.staff.id, "saver", timezone.now())
        self.assertEqual(self.put("a", {"value": 1}, client=self.client_for(self.staff)).status_code, 200)
