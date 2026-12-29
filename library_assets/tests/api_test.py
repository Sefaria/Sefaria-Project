import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.db import connection
from django.test import Client

from library_assets import services
from library_assets.models import Asset, AssetRef, AssetVersion, VerifiedAuthor
from library_assets.refs import rename_book, section_of
from sefaria.utils.chatbot import MCP_TOKEN_AUDIENCE, build_chatbot_user_token

from .helpers import page

pytestmark = pytest.mark.django_db

HOST = {"HTTP_HOST": "voices.localhost:8000"}


def client_for(user=None):
    client = Client()
    if user:
        client.force_login(user)
    return client


def send(client, method, path, body=None):
    return client.generic(method, path, json.dumps(body or {}), content_type="application/json", **HOST)


def save(user, html=None, **more):
    return send(client_for(user), "POST", "/api/assets", {"html": html or page(), **more})


def saved_id(user, html=None, **more):
    response = save(user, html, **more)
    assert response.status_code == 201, response.content
    return response.json()["asset"]["id"]


def patch(user, asset_id, **body):
    return send(client_for(user), "PATCH", f"/api/assets/{asset_id}", body)


def get(path, user=None):
    return client_for(user).get(path, **HOST)


def files(settings):
    return sorted(Path(settings.ASSETS_DIR).rglob("*.html"))


def verify(user):
    VerifiedAuthor.objects.create(user=user)


# ── Saving ──


def test_a_save_answers_with_the_asset_its_version_and_its_first_ref(owner, settings):
    answer = save(owner, sourceUrl="https://claude.ai/artifact/1").json()
    assert answer["created"] is True
    assert answer["unchanged"] is False
    assert answer["firstRef"] == "Genesis 1:1-3"
    assert answer["asset"]["visibility"] == "unlisted"
    assert answer["asset"]["sourceUrl"] == "https://claude.ai/artifact/1"
    assert answer["asset"]["manifest"]["refs"][0]["segmentRefs"] == ["Genesis 1:1", "Genesis 1:2", "Genesis 1:3"]
    assert answer["version"]["n"] == 1
    assert answer["version"]["contentUrl"] == f"https://assets.example/{answer['version']['id']}"
    assert [f.read_text() for f in files(settings)] == [page()]


def test_what_the_manifest_leaves_out_is_left_out_not_null(owner):
    manifest = save(owner).json()["asset"]["manifest"]
    assert "lang" not in manifest
    assert "label" not in manifest["refs"][0]
    assert save(owner, page(title="Hebrew", lang="he")).json()["asset"]["manifest"]["lang"] == "he"


def test_a_dry_run_stores_nothing(owner, settings):
    response = save(owner, dryRun=True)
    assert response.status_code == 200
    assert response.json()["dryRun"] is True
    assert not Asset.objects.exists()
    assert not files(settings)


def test_saving_the_same_file_again_changes_nothing(owner, settings):
    first = save(owner).json()
    again = save(owner)
    assert again.status_code == 200
    assert again.json()["unchanged"] is True
    assert again.json()["asset"]["id"] == first["asset"]["id"]
    assert len(files(settings)) == 1


def test_a_new_version_keeps_the_old_file_and_going_back_works(owner, settings):
    asset_id = saved_id(owner)
    second = save(owner, page(title="Second"), assetId=asset_id).json()
    assert (second["created"], second["version"]["n"], second["asset"]["title"]) == (False, 2, "Second")
    third = save(owner, page(), assetId=asset_id).json()
    assert third["version"]["n"] == 3
    assert len(files(settings)) == 3


def test_nobody_saves_a_version_of_anothers_asset(owner, other, settings):
    asset_id = saved_id(owner)
    assert save(other, page(title="Mine now"), assetId=asset_id).status_code == 404
    assert len(files(settings)) == 1


def test_a_bad_file_is_refused_with_every_bad_ref(owner):
    response = save(owner, page(refs=("Genesis 1:1", "Nonsense 4", "Genesis 1:99")))
    assert response.status_code == 422
    assert [p["ref"] for p in response.json()["problems"]] == ["Nonsense 4", "Genesis 1:99"]
    assert not Asset.objects.exists()


def test_size_segment_and_daily_limits(owner, settings):
    settings.ASSETS_MAX_BYTES = 2000
    assert save(owner, page(body="x" * 3000)).json()["problems"][0]["code"] == "size.too_large"
    settings.ASSETS_MAX_SEGMENTS = 2
    assert save(owner).json()["problems"][0]["code"] == "refs.too_broad"
    settings.ASSETS_MAX_SEGMENTS = 2000
    settings.ASSETS_DAILY_LIMIT = 1
    saved_id(owner)
    refused = save(owner, page(title="Another"))
    assert (refused.status_code, refused.json()["error"]["code"]) == (429, "asset.daily_limit")
    assert save(owner).status_code == 200  # a retry of a saved file is not a save


def test_deleting_does_not_reset_the_daily_limit(owner, settings):
    settings.ASSETS_DAILY_LIMIT = 1
    services.delete(owner.id, saved_id(owner))
    assert save(owner, page(title="Another")).status_code == 429


def test_the_limit_is_checked_before_the_refs_are_expanded(owner, settings, monkeypatch):
    settings.ASSETS_DAILY_LIMIT = 0
    monkeypatch.setattr("api.ref_expand.expand_ref", lambda _: pytest.fail("expanded"))
    assert save(owner).status_code == 429


def test_overlapping_refs_count_each_time_and_a_repeated_ref_is_kept_once(owner, settings):
    settings.ASSETS_MAX_SEGMENTS = 5
    asked = []
    from api import ref_expand

    expand = ref_expand.expand_ref
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(ref_expand, "expand_ref", lambda tref: asked.append(tref) or expand(tref))
        refused = save(owner, page(refs=("Genesis 1:1-3", "Genesis 1:1-4", "Genesis 1:1-5")))
    assert refused.json()["problems"][0]["code"] == "refs.too_broad"
    assert len(asked) == 2  # stops at the limit
    kept = save(owner, page(refs=("Genesis 1:1-3", "Genesis 1:1-3", "Gen 1:1-3"))).json()["asset"]["manifest"]["refs"]
    assert [r["ref"] for r in kept] == ["Genesis 1:1-3"]


def test_a_save_that_fails_after_the_file_was_written_removes_the_file(owner, settings, monkeypatch):
    def refuse(*_args, **_kwargs):
        raise RuntimeError

    monkeypatch.setattr(AssetVersion.objects, "create", refuse)
    with pytest.raises(RuntimeError):
        services.save(owner.id, page())
    assert not files(settings)
    assert not Asset.objects.exists()


def test_with_no_store_a_save_says_so(owner, settings):
    settings.ASSETS_DIR = ""
    assert save(owner).status_code == 503


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"html": 5},
        {"html": "x", "ownerId": 1},
        {"html": page(), "sourceUrl": "http://example.org"},
        {"html": page(), "sourceUrl": "javascript:alert(1)"},
        {"html": page(), "dryRun": "yes"},
    ],
)
def test_a_malformed_request_is_refused(owner, body):
    assert send(client_for(owner), "POST", "/api/assets", body).status_code == 400


def test_text_that_cannot_be_stored_is_refused(owner):
    assert save(owner, page(body="\ud800")).status_code == 422


def test_saving_needs_a_signed_in_user_and_a_csrf_token(owner):
    assert save(None).status_code == 401
    strict = Client(enforce_csrf_checks=True)
    strict.force_login(owner)
    assert send(strict, "POST", "/api/assets", {"html": page()}).status_code == 403


# ── Who sees what ──


def test_an_unlisted_asset_opens_by_its_link_but_is_not_on_the_profile(owner, other):
    asset_id = saved_id(owner)
    assert get(f"/api/assets/{asset_id}").status_code == 200
    assert get(f"/api/assets/user/{owner.id}", other).json() == {"assets": []}
    mine = get(f"/api/assets/user/{owner.id}", owner).json()
    assert [(a["id"], a["visibility"]) for a in mine["assets"]] == [(asset_id, "unlisted")]


def test_anyone_can_publish_to_their_profile_without_being_verified(owner):
    asset_id = saved_id(owner)
    assert patch(owner, asset_id, visibility="public").status_code == 200
    seen = get(f"/api/assets/user/{owner.id}").json()
    assert [a["id"] for a in seen["assets"]] == [asset_id]
    assert "visibility" not in seen["assets"][0]
    assert "verified" not in seen


def test_a_private_asset_is_only_its_owners(owner, other):
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="private")
    for path in (f"/api/assets/{asset_id}", f"/api/assets/{asset_id}/open"):
        assert get(path).status_code == 404
        assert get(path, other).status_code == 404
    assert get(f"/api/assets/{asset_id}", owner).status_code == 200
    assert get(f"/api/assets/{asset_id}/open", owner).status_code == 302


def test_a_taken_down_asset_is_gone_for_everyone_but_marked_for_its_owner(owner):
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="public")
    Asset.objects.update(hidden=True)
    assert get(f"/api/assets/{asset_id}").status_code == 404
    assert get(f"/api/assets/{asset_id}/open", owner).status_code == 404
    assert get(f"/api/assets/user/{owner.id}").json() == {"assets": []}
    assert get("/api/assets", owner).json()["assets"][0]["hidden"] is True


def test_a_deactivated_owners_assets_are_not_shown(owner):
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="public")
    User.objects.filter(pk=owner.pk).update(is_active=False)
    assert get(f"/api/assets/{asset_id}").status_code == 404
    assert get(f"/api/assets/user/{owner.id}").json() == {"assets": []}


def test_only_the_owner_changes_or_deletes(owner, other, settings):
    asset_id = saved_id(owner)
    assert patch(other, asset_id, visibility="public").status_code == 404
    assert patch(None, asset_id, visibility="public").status_code == 401
    assert patch(owner, asset_id, visibility="everyone").status_code == 400
    assert send(client_for(other), "DELETE", f"/api/assets/{asset_id}").status_code == 404
    assert Asset.objects.get().visibility == "unlisted"
    assert len(files(settings)) == 1


def test_answers_are_not_kept_by_shared_caches(owner):
    asset_id = saved_id(owner)
    assert get(f"/api/assets/{asset_id}", owner)["Cache-Control"] == "private, no-store"
    assert get(f"/api/assets/{asset_id}/open", owner)["Cache-Control"] == "private, no-store"


def test_switched_off_every_route_is_absent(owner, settings):
    asset_id = saved_id(owner)
    settings.LIBRARY_ASSETS_ENABLED = False
    assert save(owner).status_code == 404
    assert get(f"/api/assets/{asset_id}").status_code == 404
    assert get(f"/api/assets/user/{owner.id}").status_code == 404


# ── The reader's sidebar ──


def in_sidebar(ref):
    return get(f"/api/assets/ref/{ref}").json()["assets"]


def test_the_sidebar_needs_a_verified_author_and_a_public_asset(owner):
    asset_id = saved_id(owner)
    refused = patch(owner, asset_id, visibility="public", sidebar=True)
    assert (refused.status_code, refused.json()["error"]["code"]) == (403, "asset.not_verified")
    assert Asset.objects.get().visibility == "unlisted"  # refused whole
    verify(owner)
    assert patch(owner, asset_id, sidebar=True).json()["error"]["code"] == "asset.not_public"
    assert patch(owner, asset_id, visibility="public", sidebar=True).status_code == 200
    found = in_sidebar("Genesis 1")
    assert [(a["id"], a["anchorRefs"]) for a in found] == [(asset_id, ["Genesis 1:1", "Genesis 1:2", "Genesis 1:3"])]
    assert found[0]["author"]["verified"] is True
    assert [a["anchorRefs"] for a in in_sidebar("Genesis 1:2")] == [["Genesis 1:2"]]
    assert in_sidebar("Genesis 2") == []


def test_the_sidebar_keeps_the_listed_version_until_the_owner_lists_another(owner):
    verify(owner)
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="public", sidebar=True)
    save(owner, page(title="Second", refs=("Genesis 2:1",)), assetId=asset_id)
    assert in_sidebar("Genesis 1")[0]["title"] == "The Seven Days"
    row = get("/api/assets", owner).json()["assets"][0]
    assert (row["title"], row["inSidebar"], row["sidebarIsCurrent"]) == ("Second", True, False)
    patch(owner, asset_id, sidebar=True)
    assert in_sidebar("Genesis 1") == []
    assert in_sidebar("Genesis 2")[0]["title"] == "Second"


@pytest.mark.parametrize("change", ["private", "off", "unverified", "hidden", "deleted"])
def test_what_takes_an_asset_out_of_the_sidebar(owner, change):
    verify(owner)
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="public", sidebar=True)
    assert in_sidebar("Genesis 1")
    if change == "private":
        patch(owner, asset_id, visibility="private")
        assert not AssetRef.objects.exists()
    elif change == "off":
        patch(owner, asset_id, sidebar=False)
    elif change == "unverified":
        VerifiedAuthor.objects.all().delete()
    elif change == "hidden":
        Asset.objects.update(hidden=True)
    else:
        assert send(client_for(owner), "DELETE", f"/api/assets/{asset_id}").status_code == 204
    assert in_sidebar("Genesis 1") == []


def test_a_ref_sefaria_does_not_know_is_refused():
    assert get("/api/assets/ref/Nonsense 4").status_code == 400


# ── Renames, deletion, MCP ──


def test_a_renamed_book_is_followed_and_a_longer_title_is_left_alone(owner):
    verify(owner)
    asset_id = saved_id(owner)
    patch(owner, asset_id, visibility="public", sidebar=True)
    asset = Asset.objects.get()
    AssetRef.objects.create(asset=asset, segment_ref="Genesis Rabbah 1:1", section_ref="Genesis Rabbah 1", position=99)
    rename_book("Genesis", "Bereshit")
    assert set(AssetRef.objects.values_list("section_ref", flat=True)) == {"Bereshit 1", "Genesis Rabbah 1"}
    assert AssetVersion.objects.get().declared_refs == ["Bereshit 1:1-3"]
    ref = AssetVersion.objects.get().manifest["refs"][0]
    assert (ref["ref"], ref["sectionRefs"], ref["segmentRefs"][0]) == ("Bereshit 1:1-3", ["Bereshit 1"], "Bereshit 1:1")
    assert ref["sourceRef"] == "Genesis 1:1-3"  # what the file itself says


def test_renaming_a_book_reaches_the_listener(monkeypatch):
    from sefaria.model import abstract, dependencies, text

    listeners = [c for c in abstract.deps[(text.Index, "attributeChange", "title")] if "library_assets" in c.__name__]
    assert listeners == [dependencies.process_index_title_change_in_library_assets]
    calls = []
    monkeypatch.setattr("library_assets.refs.rename_book", lambda old, new: calls.append((old, new)))
    listeners[0](None, old="Genesis", new="Bereshit")
    assert calls == [("Genesis", "Bereshit")]


def test_a_failed_rename_is_logged_and_does_not_stop_the_other_listeners(monkeypatch):
    from sefaria.model import dependencies

    def refuse(*_):
        raise RuntimeError

    monkeypatch.setattr("library_assets.refs.rename_book", refuse)
    dependencies.process_index_title_change_in_library_assets(None, old="Genesis", new="Bereshit")


def test_section_of_picks_the_longest_match():
    assert section_of("Pesach Haggadah, Kadesh 5", ["Pesach Haggadah, Kadesh"]) == "Pesach Haggadah, Kadesh"
    assert section_of("Genesis 1:1", ["Genesis 1", "Genesis 10"]) == "Genesis 1"
    assert section_of("Genesis 10:1", ["Genesis 1", "Genesis 10"]) == "Genesis 10"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("how", ["asset", "account"])
def test_deleting_removes_the_rows_and_the_files(owner, settings, how):
    asset_id = saved_id(owner)
    save(owner, page(title="Second"), assetId=asset_id)
    assert len(files(settings)) == 2
    if how == "asset":
        send(client_for(owner), "DELETE", f"/api/assets/{asset_id}")
    else:
        User.objects.get(pk=owner.pk).delete()
    assert not AssetVersion.objects.exists()
    assert not files(settings)


MCP_SECRET = "test-only-mcp-secret-0123456789abcdef"


def test_an_mcp_token_saves_without_csrf_and_does_nothing_else(owner, settings):
    settings.MCP_TOKEN_SECRET = MCP_SECRET
    token = build_chatbot_user_token(owner.id, MCP_SECRET, ttl_hours=1, aud=MCP_TOKEN_AUDIENCE)
    client = Client(enforce_csrf_checks=True, headers={"X-Session-ID": token})
    asset_id = send(client, "POST", "/api/assets", {"html": page()}).json()["asset"]["id"]
    assert Asset.objects.get().owner == owner
    assert send(client, "GET", "/api/assets").status_code == 401
    assert send(client, "PATCH", f"/api/assets/{asset_id}", {"visibility": "public"}).status_code == 403
    assert send(client, "DELETE", f"/api/assets/{asset_id}").status_code == 403
    assert Asset.objects.get().visibility == "unlisted"


@pytest.mark.django_db(transaction=True)
def test_parallel_saves_of_one_file_make_one_asset(owner, settings):
    def run(_):
        try:
            return services.save(owner.id, page())["created"]
        finally:
            connection.close()

    with ThreadPoolExecutor(4) as pool:
        created = list(pool.map(run, range(4)))
    assert created.count(True) == 1
    assert Asset.objects.count() == 1
    assert len(files(settings)) == 1
