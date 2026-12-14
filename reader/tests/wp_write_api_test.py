"""
Write-path characterization: thin HTTP smoke tests over the text-storage write endpoints
(Django test client). Pins status codes, response payloads, auth errors, and the resulting
state as seen through the ORM. The ORM-level behaviour is pinned in sefaria/model/tests/wp_*_test.py.

All records are synthetic ``WPChar`` records (see sefaria/model/tests/write_path_support.py);
users carry synthetic ids (reader/conftest.py).
"""

import json

import pytest
from django.test import Client

import sefaria.model as model
import sefaria.tracker as tracker
from reader.conftest import create_test_user, purge_test_profiles
from sefaria.model.tests.write_path_support import (
    BACKEND,
    TEST_UID,
    TitleRegistry,
    make_simple_index,
    make_version,
    simple_index_dict,
    vtitle,
)

# Every test here needs Postgres (Django users); granting it module-wide also covers fixtures
# that save Index records before the user fixtures run (a library rebuild triggered by another
# process can read Django-managed data).
pytestmark = pytest.mark.django_db


@pytest.fixture
def titles():
    reg = TitleRegistry()
    yield reg
    reg.purge()


@pytest.fixture
def staff(db):
    user = create_test_user("wpchar-staff", superuser=False)
    user.is_staff = True
    user.save()
    client = Client()
    client.force_login(user)
    yield client, user
    purge_test_profiles(user)


@pytest.fixture
def regular(db):
    user = create_test_user("wpchar-user")
    client = Client()
    client.force_login(user)
    yield client, user
    purge_test_profiles(user)


def _url(s):
    return s.replace(" ", "_")


def _json(response):
    return json.loads(response.content)


class TestIndexApi:
    def test_staff_post_creates_index(self, titles, staff):
        client, user = staff
        title, he = titles.new("ApiIdx")
        r = client.post(f"/api/v2/raw/index/{_url(title)}", {"json": json.dumps(simple_index_dict(title, he))})
        assert r.status_code == 200
        body = _json(r)
        assert body["title"] == title
        assert body["schema"]["sectionNames"] == ["Chapter", "Verse"]
        assert model.library.get_index(title).title == title
        assert model.HistorySet({"title": title, "rev_type": "add index", "user": user.id}).count() == 1

    def test_legacy_post_returns_old_style_contents(self, titles, staff):
        client, _ = staff
        title, he = titles.new("ApiIdxLegacy")
        payload = {
            "title": title,
            "heTitle": he,
            "titleVariants": [title],
            "sectionNames": ["Chapter", "Paragraph"],
            "categories": ["Musar"],
        }
        r = client.post(f"/api/index/{_url(title)}", {"json": json.dumps(payload)})
        assert r.status_code == 200
        assert title in _json(r)["titleVariants"]

    def test_validation_error_payload(self, titles, staff):
        client, _ = staff
        title, he = titles.new("ApiIdxBad")
        d = simple_index_dict(title, he, categories=["WPChar Nowhere"])
        r = client.post(f"/api/v2/raw/index/{_url(title)}", {"json": json.dumps(d)})
        assert r.status_code == 200
        assert _json(r) == {"error": "You must create category WPChar Nowhere before adding texts to it."}

    @pytest.mark.parametrize("who", ["anon", "regular"])
    def test_non_staff_rejected(self, titles, regular, who):
        client = Client() if who == "anon" else regular[0]
        title, he = titles.new("ApiIdxAnon")
        r = client.post(f"/api/v2/raw/index/{_url(title)}", {"json": json.dumps(simple_index_dict(title, he))})
        assert r.status_code == 200
        assert _json(r) == {"error": "Authentication failed. Must be staff or provide a valid API key."}
        assert model.IndexSet({"title": title}).count() == 0

    def test_staff_delete_index(self, titles, staff):
        client, user = staff
        title, he = titles.new("ApiIdxDel")
        make_simple_index(title, he)
        r = client.delete(f"/api/index/{_url(title)}")
        assert (r.status_code, _json(r)) == (200, {"status": "ok"})
        assert model.IndexSet({"title": title}).count() == 0
        assert model.HistorySet({"title": title, "rev_type": "delete index", "user": user.id}).count() == 1

    def test_regular_delete_index_rejected(self, titles, regular):
        client, _ = regular
        title, he = titles.new("ApiIdxNoDel")
        make_simple_index(title, he)
        r = client.delete(f"/api/index/{_url(title)}")
        assert _json(r) == {"error": "Only moderators can delete indices."}
        assert model.IndexSet({"title": title}).count() == 1


class TestTextsApi:
    @pytest.fixture
    def book(self, titles):
        title, he = titles.new("ApiText")
        make_simple_index(title, he)
        return title

    def test_staff_post_text(self, book, staff):
        client, user = staff
        vt = vtitle("Api En")
        payload = {
            "text": ["a", "<b>b</b>"],
            "versionTitle": vt,
            "versionSource": "https://x.example",
            "language": "en",
        }
        r = client.post(f"/api/texts/{_url(book)}.1", {"json": json.dumps(payload)})
        assert r.status_code == 200
        assert _json(r) == {"status": "ok", "versionTitle": vt}
        assert model.Ref(f"{book} 1").text("en", vtitle=vt).text == ["a", "<b>b</b>"]
        assert model.HistorySet({"ref": f"{book} 1:1", "user": user.id, "rev_type": "add text"}).count() == 1
        # CHARACTERIZATION: the API defaults count_after to 0, so version state is not refreshed. On Postgres the
        # state is the availability summary the write keeps right in its own transaction, so it is never stale.
        assert model.StateNode(book).get_available_counts("en") == ([1, 2] if BACKEND == "postgres" else [0, 0])

    def test_regular_user_can_post_text(self, book, regular):
        # CHARACTERIZATION: any logged-in user (not only staff) may write text through /api/texts.
        client, _ = regular
        payload = {"text": "x", "versionTitle": vtitle("Api Regular"), "language": "he"}
        r = client.post(f"/api/texts/{_url(book)}.1.1", {"json": json.dumps(payload)})
        assert _json(r) == {"status": "ok", "versionTitle": vtitle("Api Regular")}
        assert model.Version().load({"title": book, "versionTitle": vtitle("Api Regular")}).direction == "rtl"

    def test_depth_error_payload(self, book, staff):
        client, _ = staff
        payload = {"text": ["a"], "versionTitle": vtitle("Api Bad"), "language": "en"}
        r = client.post(f"/api/texts/{_url(book)}.1.1", {"json": json.dumps(payload)})
        assert r.status_code == 200
        assert _json(r)["error"].startswith("Text Structure Mismatch.")

    def test_anonymous_post_rejected(self, book):
        payload = {"text": "x", "versionTitle": vtitle("Api Anon"), "language": "en"}
        r = Client().post(f"/api/texts/{_url(book)}.1.1", {"json": json.dumps(payload)})
        assert _json(r) == {"error": "You must be logged in or use an API key to save texts."}
        assert model.VersionSet({"title": book}).count() == 0

    def test_missing_json(self, book, staff):
        r = staff[0].post(f"/api/texts/{_url(book)}.1.1", {})
        assert _json(r) == {"error": "Missing 'json' parameter in post data."}

    def test_delete_version(self, book, staff, regular):
        vt = vtitle("Api Del")
        make_version(book, vt, chapter=[["a"]])
        r = regular[0].delete(f"/api/texts/{_url(book)}?ven={_url(vt)}")
        assert _json(r) == {"error": "Only moderators can delete texts."}
        r = staff[0].delete(f"/api/texts/{_url(book)}?ven={_url(vt)}")
        assert _json(r) == {"status": "ok"}
        assert model.VersionSet({"title": book}).count() == 0
        h = model.HistorySet({"title": book, "rev_type": "delete text"})
        assert (h.count(), h[0].version, h[0].language) == (1, vt, "en")


class TestLinksApi:
    @pytest.fixture
    def book(self, titles):
        title, he = titles.new("ApiLink")
        make_simple_index(title, he)
        tracker.modify_text(TEST_UID, model.Ref(f"{title} 1"), vtitle("ApiLink En"), "en", ["a", "b"], direction="ltr")
        return title

    def test_post_and_delete_link(self, book, staff):
        client, user = staff
        link = {"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "reference"}
        r = client.post("/api/links/", {"json": json.dumps(link)})
        assert (r.status_code, _json(r)) == (200, [{"status": "ok"}])
        saved = model.LinkSet(model.Ref(f"{book} 1:1"))
        assert [x.refs for x in saved] == [["Genesis 1:1", f"{book} 1:1"]]
        # posting the same link again reports the duplicate per item
        r = client.post("/api/links/", {"json": json.dumps(link)})
        assert "Link already exists" in _json(r)[0]["error"]

        r = client.delete(f"/api/links/{saved[0]._id}")
        assert _json(r) == {"response": "ok"}
        assert model.LinkSet(model.Ref(book)).count() == 0
        assert model.HistorySet({"rev_type": "delete link", "user": user.id, "old.refs": f"{book} 1:1"}).count() == 1

    def test_delete_links_by_ref(self, book, staff):
        client, _ = staff
        model.Link({"refs": [f"{book} 1:1-2", "Genesis 2:1"], "type": "x"}).save()
        r = client.delete(f"/api/links/{_url(book)}.1.2")
        assert _json(r) == [{"status": f"ok. Link: Genesis 2:1 | {book} 1:1-2 Deleted"}]
        r = client.delete(f"/api/links/{_url(book)}.1.2")
        assert _json(r) == {"error": f"No links found for {book} 1:2"}

    def test_regular_user_can_post_but_not_delete(self, book, regular):
        client, _ = regular
        r = client.post("/api/links/", {"json": json.dumps({"refs": [f"{book} 1:2", "Genesis 1:2"], "type": "x"})})
        assert _json(r) == [{"status": "ok"}]
        link = model.LinkSet(model.Ref(f"{book} 1:2"))[0]
        r = client.delete(f"/api/links/{link._id}")
        assert _json(r) == {"error": "Only Sefaria Moderators can delete links."}

    def test_anonymous_rejected(self, book):
        r = Client().post("/api/links/", {"json": json.dumps({"refs": [f"{book} 1:1", "Genesis 1:1"], "type": "x"})})
        assert _json(r) == {"error": "You must be logged in or use an API key to add, edit or delete links."}
        assert model.LinkSet(model.Ref(book)).count() == 0


class TestVersionFlagsApi:
    def test_staff_updates_metadata_and_renames(self, titles, staff):
        client, user = staff
        title, he = titles.new("ApiFlags")
        make_simple_index(title, he)
        vt, new_vt = vtitle("Flags"), vtitle("Flags Renamed")
        make_version(title, vt, chapter=[["a"]], license="CC-BY")
        flags = {"versionNotes": "notes", "license": "", "priority": 3, "newVersionTitle": new_vt}
        r = client.post(f"/api/version/flags/{_url(title)}/en/{_url(vt)}", {"json": json.dumps(flags)})
        assert _json(r) == {"status": "ok"}
        v = model.Version().load({"title": title, "versionTitle": new_vt})
        assert (v.versionNotes, v.priority, hasattr(v, "license")) == ("notes", 3.0, False)
        assert model.Ref(f"{title} 1:1").text("en", vtitle=new_vt).text == "a"
        assert model.HistorySet({"title": title, "rev_type": "edit version_metadata", "user": user.id}).count() == 1

    def test_non_staff_rejected(self, titles, regular):
        title, he = titles.new("ApiFlagsNo")
        make_simple_index(title, he)
        vt = vtitle("FlagsNo")
        make_version(title, vt)
        r = regular[0].post(
            f"/api/version/flags/{_url(title)}/en/{_url(vt)}", {"json": json.dumps({"versionNotes": "x"})}
        )
        assert _json(r) == {"error": "Unauthorized"}
        r = Client().post(
            f"/api/version/flags/{_url(title)}/en/{_url(vt)}", {"json": json.dumps({"versionNotes": "x"})}
        )
        assert _json(r) == {"error": "You must be logged in or use an API key to perform this action."}
        assert not hasattr(model.Version().load({"title": title, "versionTitle": vt}), "versionNotes")
