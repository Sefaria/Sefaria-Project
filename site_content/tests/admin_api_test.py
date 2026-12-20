import json
import threading
import time
from io import BytesIO
from unittest import mock

import pytest
from django.contrib.auth.models import User
from django.db import connection, transaction
from django.test import Client
from PIL import Image

from site_content import admin_api, auth
from site_content.cache import get_content_version
from site_content.models import ContentChange, JobPosting, Message, Product, ProductCallToAction, TeamMember
from site_content.serializers import apply_item

from .helpers import (
    banner_item,
    job_posting_item,
    modal_item,
    product_item,
    sidebar_ad_item,
    team_member_item,
)

pytestmark = pytest.mark.django_db

TOKEN = "test-hub-token-0123456789"
EDITOR = "Editor@Sefaria.org"
BASE = "/api/admin/site-content/"
BUCKET = "test-bucket"

BUILDERS = {
    "messages": banner_item,
    "sidebar-ads": sidebar_ad_item,
    "team-members": team_member_item,
    "job-postings": job_posting_item,
    "products": product_item,
}


@pytest.fixture(autouse=True)
def _hub_settings(settings):
    settings.SITE_CONTENT_HUB_TOKEN = TOKEN
    settings.SITE_CONTENT_IMAGE_BUCKET = BUCKET


@pytest.fixture
def client():
    return Client(enforce_csrf_checks=True)


def hub_headers(token=TOKEN, user=EDITOR, request_id="req-1"):
    headers = {}
    if token is not None:
        headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
    if user is not None:
        headers["HTTP_X_HUB_USER"] = user
    if request_id is not None:
        headers["HTTP_X_REQUEST_ID"] = request_id
    return headers


def call(client, method, path, body=None, raw=None, **headers):
    kwargs = {**hub_headers(), **headers}
    if body is not None or raw is not None:
        kwargs["data"] = raw if raw is not None else json.dumps(body)
        kwargs["content_type"] = "application/json"
    return getattr(client, method)(BASE + path, **kwargs)


def create(client, collection, item):
    response = call(client, "post", f"{collection}/", item)
    assert response.status_code == 201, response.content
    return response.json()


def without_read_only(item):
    return {k: v for k, v in item.items() if k not in ("id", "created_at", "updated_at", "updated_by")}


# ---------------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ["messages/", "meta/", "images/"])
def test_missing_token_is_401(client, path):
    response = call(client, "get", path, HTTP_AUTHORIZATION="")
    assert response.status_code == 401
    assert response.json() == {"error": "unauthorized"}
    assert response["WWW-Authenticate"].startswith("Bearer")


@pytest.mark.parametrize("header", ["Bearer wrong", f"Basic {TOKEN}", f"Token {TOKEN}", "Bearer ", TOKEN])
def test_wrong_or_malformed_token_is_401(client, header):
    assert call(client, "get", "messages/", HTTP_AUTHORIZATION=header).status_code == 401


@pytest.mark.parametrize("value", [None, ""])
def test_unset_token_setting_is_503_and_never_open(client, settings, value):
    settings.SITE_CONTENT_HUB_TOKEN = value
    for headers in (hub_headers(), hub_headers(token="")):
        response = client.get(BASE + "messages/", **headers)
        assert response.status_code == 503
        assert response.json() == {"error": "not_configured"}


@pytest.mark.parametrize(
    "user",
    [
        None,
        "",
        "editor@example.org",
        "editor@evil.sefaria.org",
        "editor@sefaria.org.evil.com",
        "not an email@sefaria.org",
        "@sefaria.org",
    ],
)
def test_bad_hub_user_is_403(client, user):
    response = (
        call(client, "get", "messages/", HTTP_X_HUB_USER=user)
        if user is not None
        else client.get(BASE + "messages/", **hub_headers(user=None))
    )
    assert response.status_code == 403
    assert response.json() == {"error": "forbidden"}


def test_session_alone_is_refused(client):
    staff = User.objects.create_user("staff", "staff@sefaria.org", "pw", is_staff=True, is_superuser=True)
    client.force_login(staff)
    response = client.get(BASE + "messages/", HTTP_X_HUB_USER="staff@sefaria.org")
    assert response.status_code == 401
    response = client.post(BASE + "messages/", data=json.dumps(banner_item()), content_type="application/json")
    assert response.status_code == 401
    assert not Message.objects.exists()


def test_token_is_compared_in_constant_time(client):
    with mock.patch.object(auth.hmac, "compare_digest", wraps=auth.hmac.compare_digest) as compare:
        assert call(client, "get", "messages/").status_code == 200
        assert call(client, "get", "messages/", HTTP_AUTHORIZATION="Bearer nope").status_code == 401
    assert compare.call_count == 2
    assert compare.call_args_list[0].args == (TOKEN.encode(), TOKEN.encode())


def test_refusals_are_logged_without_secrets(client):
    with mock.patch.object(auth, "logger") as logger:
        call(client, "get", "messages/", HTTP_AUTHORIZATION="Bearer secret-guess")
        call(client, "get", "messages/", HTTP_X_HUB_USER="x@example.org")
    assert [c.args[0] for c in logger.warning.call_args_list] == ["site_content_admin_refused"] * 2
    logged = repr(logger.warning.call_args_list)
    assert "secret-guess" not in logged and TOKEN not in logged


def test_validation_and_conflict_refusals_are_logged_without_values(client):
    created = create(client, "job-postings", job_posting_item())
    with mock.patch.object(auth, "logger") as logger:
        call(client, "post", "messages/", banner_item(end_at="2000-01-01T00:00:00Z", secret_field="secret-value"))
        call(client, "delete", f"job-postings/{created['id']}?version=7")
        assert call(client, "get", "messages/").status_code == 200
    assert [c.args[0] for c in logger.warning.call_args_list] == ["site_content_admin_refused"] * 2
    invalid, conflict = (c.kwargs for c in logger.warning.call_args_list)
    assert invalid["status"] == 400 and invalid["reason"] == "validation failed"
    assert {"end_at", "secret_field"} <= set(invalid["fields"])
    assert invalid["actor"] == EDITOR.lower() and invalid["request_id"] == "req-1"
    assert conflict["status"] == 409 and conflict["reason"] == "conflict" and conflict["fields"] == []
    logged = repr(logger.warning.call_args_list)
    assert "secret-value" not in logged and TOKEN not in logged


def test_csrf_is_not_required_with_the_token(client):
    assert call(client, "post", "job-postings/", job_posting_item()).status_code == 201


def test_hub_user_is_lowercased_and_request_id_sanitised(client):
    long_id = "abc<script>" + "x" * 200
    item = create_with_headers(client, HTTP_X_REQUEST_ID=long_id)
    assert item["updated_by"] == "editor@sefaria.org"
    change = ContentChange.objects.get()
    assert change.actor == "editor@sefaria.org"
    assert change.request_id == ("abcscript" + "x" * 200)[:100]


def create_with_headers(client, **headers):
    response = call(client, "post", "job-postings/", job_posting_item(), **headers)
    assert response.status_code == 201
    return response.json()


def test_parse_hub_user_and_sanitize_request_id_units():
    assert auth.parse_hub_user(" A.B@SEFARIA.ORG ") == "a.b@sefaria.org"
    assert auth.parse_hub_user("a@sefaria.org\nx") is None
    assert auth.sanitize_request_id("ok-1_2.3:4\r\nbad") == "ok-1_2.3:4bad"
    assert auth.sanitize_request_id(None) == ""


# ---------------------------------------------------------------------------
# CRUD
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("collection", list(BUILDERS))
def test_create_get_list_round_trip(client, collection):
    created = create(client, collection, BUILDERS[collection]())
    assert created["version"] == 1
    assert created["updated_by"] == "editor@sefaria.org"
    fetched = call(client, "get", f"{collection}/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json() == created
    listed = call(client, "get", f"{collection}/").json()
    assert listed == {"items": [created]}


@pytest.mark.parametrize("collection", list(BUILDERS))
def test_put_replaces_and_bumps_version(client, collection):
    created = create(client, collection, BUILDERS[collection]())
    body = without_read_only(created)
    body["enabled"] = False
    response = call(client, "put", f"{collection}/{created['id']}", body)
    assert response.status_code == 200, response.content
    updated = response.json()
    assert updated["version"] == 2
    assert updated["enabled"] is False
    assert updated["created_at"] == created["created_at"]


def test_put_removes_dropped_locale_and_replaces_call_to_actions(client):
    created = create(client, "products", product_item())
    body = without_read_only(created)
    body["call_to_actions"] = [created["call_to_actions"][1]]
    body["call_to_actions"][0]["locales"] = {"en": {"url": "/c", "text": "Only"}}
    updated = call(client, "put", f"products/{created['id']}", body).json()
    assert [cta["id"] for cta in updated["call_to_actions"]] == [created["call_to_actions"][1]["id"]]
    assert updated["call_to_actions"][0]["locales"] == {"en": {"url": "/c", "text": "Only"}}
    assert ProductCallToAction.objects.count() == 1

    team = create(client, "team-members", team_member_item())
    body = without_read_only(team)
    del body["locales"]["he"]
    assert set(call(client, "put", f"team-members/{team['id']}", body).json()["locales"]) == {"en"}


def test_list_filters_messages_by_kind_and_orders_newest_start_first(client):
    banner = create(client, "messages", banner_item())
    later = create(client, "messages", banner_item(internal_name="later", start_at="2030-01-05T00:00:00Z"))
    modal = create(client, "messages", modal_item())
    assert [i["id"] for i in call(client, "get", "messages/?kind=banner").json()["items"]] == [
        later["id"],
        banner["id"],
    ]
    assert [i["id"] for i in call(client, "get", "messages/?kind=modal").json()["items"]] == [modal["id"]]
    assert len(call(client, "get", "messages/").json()["items"]) == 3


def test_list_includes_disabled_and_orders_products_by_rank(client):
    second = create(client, "products", product_item(rank=2, enabled=False))
    first = create(client, "products", product_item(rank=1))
    assert [i["id"] for i in call(client, "get", "products/").json()["items"]] == [first["id"], second["id"]]


def test_bad_kind_filter_is_400(client):
    assert call(client, "get", "messages/?kind=popup").json() == {
        "errors": {"kind": ["Must be one of: banner, modal."]}
    }
    assert call(client, "get", "products/?kind=banner").status_code == 400


def test_unknown_collection_and_item_are_404(client):
    assert call(client, "get", "pages/").status_code == 404
    assert call(client, "get", "messages/00000000-0000-0000-0000-000000000000").status_code == 404
    assert call(client, "get", "messages/not-a-uuid").status_code == 404
    response = call(client, "put", "messages/00000000-0000-0000-0000-000000000000", {**banner_item(), "version": 1})
    assert response.status_code == 404


def test_wrong_method_is_405(client):
    assert call(client, "delete", "messages/").status_code == 405
    assert call(client, "post", "meta/", {}).status_code == 405
    assert call(client, "get", "images/").status_code == 405


def test_patch_toggles_only_enabled(client):
    created = create(client, "messages", banner_item(enabled=True))
    response = call(client, "patch", f"messages/{created['id']}", {"enabled": False, "version": 1})
    assert response.status_code == 200
    toggled = response.json()
    assert toggled["enabled"] is False and toggled["version"] == 2
    assert without_read_only({**toggled, "enabled": True, "version": 1}) == without_read_only(created)


@pytest.mark.parametrize(
    ("body", "errors"),
    [
        ({"enabled": False}, {"version": ["A positive integer version is required."]}),
        ({"enabled": "no", "version": 1}, {"enabled": ["Must be true or false."]}),
        ({"enabled": True, "version": 1, "internal_name": "x"}, {"internal_name": ["Unknown field."]}),
        ([], {"non_field_errors": ["Body must be a JSON object."]}),
    ],
)
def test_patch_validation(client, body, errors):
    created = create(client, "messages", banner_item())
    response = call(client, "patch", f"messages/{created['id']}", body)
    assert response.status_code == 400
    assert response.json() == {"errors": errors}


def test_delete_with_version(client):
    created = create(client, "products", product_item())
    assert call(client, "delete", f"products/{created['id']}?version=1").status_code == 204
    assert not Product.objects.exists()
    assert not ProductCallToAction.objects.exists()
    assert call(client, "get", f"products/{created['id']}").status_code == 404


@pytest.mark.parametrize("query", ["", "?version=", "?version=abc", "?version=0", "?version=-1"])
def test_delete_requires_a_version(client, query):
    created = create(client, "job-postings", job_posting_item())
    response = call(client, "delete", f"job-postings/{created['id']}{query}")
    assert response.status_code == 400
    assert response.json() == {"errors": {"version": ["A positive integer version is required."]}}
    assert JobPosting.objects.exists()


# ---------------------------------------------------------------------------
# version conflicts
# ---------------------------------------------------------------------------


def test_put_with_stale_version_is_409_with_current(client):
    created = create(client, "messages", banner_item())
    body = {**without_read_only(created), "internal_name": "first"}
    assert call(client, "put", f"messages/{created['id']}", body).status_code == 200
    response = call(
        client,
        "put",
        f"messages/{created['id']}",
        {**body, "internal_name": "second"},
        HTTP_X_HUB_USER="other@sefaria.org",
    )
    assert response.status_code == 409
    payload = response.json()
    assert payload["error"] == "conflict"
    assert payload["current"]["version"] == 2
    assert payload["current"]["internal_name"] == "first"
    assert payload["current"]["updated_by"] == "editor@sefaria.org"
    assert Message.objects.get().internal_name == "first"


def test_patch_and_delete_with_stale_version_are_409(client):
    created = create(client, "team-members", team_member_item())
    call(client, "patch", f"team-members/{created['id']}", {"enabled": False, "version": 1})
    assert call(client, "patch", f"team-members/{created['id']}", {"enabled": True, "version": 1}).status_code == 409
    response = call(client, "delete", f"team-members/{created['id']}?version=1")
    assert response.status_code == 409
    assert response.json()["current"]["version"] == 2
    assert TeamMember.objects.exists()


def test_put_requires_version(client):
    created = create(client, "messages", banner_item())
    body = without_read_only(created)
    for version in (None, "1", True, 0):
        body["version"] = version
        response = call(client, "put", f"messages/{created['id']}", body)
        assert response.status_code == 400
        assert response.json() == {"errors": {"version": ["A positive integer version is required."]}}


@pytest.mark.django_db(transaction=True)
def test_concurrent_put_waits_for_the_row_lock_and_conflicts():
    if connection.vendor != "postgresql":
        pytest.skip("row locks need Postgres")
    instance = apply_item(JobPosting, job_posting_item(), updated_by="seed@sefaria.org")
    body = {**job_posting_item(title="from the hub"), "version": 1}
    result = {}

    def hub_put():
        try:
            response = Client().put(
                f"{BASE}job-postings/{instance.pk}",
                data=json.dumps(body),
                content_type="application/json",
                **hub_headers(),
            )
            result["status"] = response.status_code
            result["body"] = response.json()
        finally:
            connection.close()

    with transaction.atomic():
        locked = JobPosting.objects.select_for_update().get(pk=instance.pk)
        thread = threading.Thread(target=hub_put)
        thread.start()
        time.sleep(0.5)
        assert "status" not in result, "the PUT must wait for the lock"
        locked.title = "from admin"
        locked.save()
    thread.join(timeout=10)
    assert result["status"] == 409
    assert result["body"]["current"]["title"] == "from admin"
    assert result["body"]["current"]["version"] == 2
    assert JobPosting.objects.get().title == "from admin"


# ---------------------------------------------------------------------------
# validation and bodies
# ---------------------------------------------------------------------------


def test_validation_errors_are_path_keyed(client):
    item = product_item()
    item["locales"]["en"]["description"] = ""
    item["call_to_actions"][0]["locales"]["en"]["url"] = "javascript:alert(1)"
    response = call(client, "post", "products/", item)
    assert response.status_code == 400
    errors = response.json()["errors"]
    assert "locales.en.description" in errors
    assert "call_to_actions.0.locales.en.url" in errors
    assert not Product.objects.exists()


def test_whole_item_errors_use_non_field_errors(client):
    response = call(client, "post", "messages/", ["not", "an", "object"])
    assert response.json() == {"errors": {"non_field_errors": ["Expected a JSON object."]}}


def test_unknown_fields_are_rejected(client):
    response = call(client, "post", "messages/", banner_item(is_admin=True, locales={"en": {"text": "x", "evil": 1}}))
    assert response.status_code == 400
    assert response.json()["errors"] == {"is_admin": ["Unknown field."], "locales.en.evil": ["Unknown field."]}


def test_read_only_fields_cannot_be_mass_assigned(client):
    body = banner_item(
        id="11111111-1111-1111-1111-111111111111",
        version=99,
        updated_by="ceo@sefaria.org",
        strapi_document_id="spoofed",
        created_at="2000-01-01T00:00:00Z",
    )
    created = create(client, "messages", body)
    assert created["id"] != "11111111-1111-1111-1111-111111111111"
    assert created["version"] == 1
    assert created["updated_by"] == "editor@sefaria.org"
    assert created["strapi_document_id"] is None
    assert not created["created_at"].startswith("2000")


def test_invalid_json_is_400(client):
    response = call(client, "post", "messages/", raw="{not json")
    assert response.status_code == 400
    assert response.json() == {"errors": {"non_field_errors": ["Body must be a JSON object."]}}


def test_json_body_over_1mb_is_413(client):
    item = banner_item()
    item["locales"]["en"]["text"] = "x" * (admin_api.JSON_MAX_BYTES + 1)
    response = call(client, "post", "messages/", item)
    assert response.status_code == 413
    assert response.json()["error"] == "too_large"
    assert not Message.objects.exists()


def test_validation_failure_on_put_writes_nothing(client):
    created = create(client, "messages", banner_item())
    body = {**without_read_only(created), "end_at": "2029-01-01T00:00:00Z"}
    response = call(client, "put", f"messages/{created['id']}", body)
    assert response.status_code == 400
    assert "end_at" in response.json()["errors"]
    assert Message.objects.get().version == 1
    assert ContentChange.objects.count() == 1


# ---------------------------------------------------------------------------
# audit, log and cache
# ---------------------------------------------------------------------------


def test_every_write_records_an_audit_row(client):
    created = create(client, "messages", banner_item())
    body = {**without_read_only(created), "internal_name": "renamed"}
    call(client, "put", f"messages/{created['id']}", body)
    call(client, "patch", f"messages/{created['id']}", {"enabled": False, "version": 2})
    call(client, "delete", f"messages/{created['id']}?version=3")
    changes = list(ContentChange.objects.order_by("id"))
    assert [c.action for c in changes] == ["create", "update", "toggle", "delete"]
    assert {c.actor for c in changes} == {"editor@sefaria.org"}
    assert {c.request_id for c in changes} == {"req-1"}
    assert {c.model for c in changes} == {"message"}
    assert {c.object_id for c in changes} == {created["id"]}
    create_row, update_row, toggle_row, delete_row = changes
    assert create_row.before is None and create_row.after["version"] == 1
    assert update_row.before["internal_name"] == "test-banner"
    assert update_row.after["internal_name"] == "renamed"
    assert toggle_row.before["enabled"] is True and toggle_row.after["enabled"] is False
    assert delete_row.before["version"] == 3 and delete_row.after is None


def test_refused_and_failed_writes_record_nothing(client):
    call(client, "post", "messages/", banner_item(), HTTP_AUTHORIZATION="Bearer x")
    call(client, "post", "messages/", banner_item(internal_name=""))
    assert not ContentChange.objects.exists()


def test_writes_log_and_bump_cache_after_commit(client, django_capture_on_commit_callbacks):
    version = get_content_version()
    with mock.patch.object(admin_api, "logger") as logger, django_capture_on_commit_callbacks(execute=True):
        created = create(client, "job-postings", job_posting_item())
    assert get_content_version() > version
    logger.info.assert_called_once_with(
        "site_content_change",
        actor="editor@sefaria.org",
        action="create",
        model="jobposting",
        object_id=created["id"],
        version=1,
        request_id="req-1",
    )


def test_conflict_does_not_log_or_bump(client, django_capture_on_commit_callbacks):
    created = create(client, "job-postings", job_posting_item())
    version = get_content_version()
    with (
        mock.patch.object(admin_api, "logger") as logger,
        django_capture_on_commit_callbacks(execute=True) as callbacks,
    ):
        call(client, "delete", f"job-postings/{created['id']}?version=7")
    assert callbacks == []
    assert get_content_version() == version
    logger.info.assert_not_called()


# ---------------------------------------------------------------------------
# images
# ---------------------------------------------------------------------------


def image_bytes(fmt="PNG", size=(4, 3), **save_options):
    out = BytesIO()
    Image.new("RGB", size, (200, 30, 30)).save(out, format=fmt, **save_options)
    return out.getvalue()


@pytest.fixture
def uploads(monkeypatch):
    calls = []

    def fake_upload(path, filename, bucket):
        with open(path, "rb") as handle:
            calls.append({"path": path, "filename": filename, "bucket": bucket, "data": handle.read()})
        return f"https://storage.googleapis.com/{bucket}/{filename}"

    monkeypatch.setattr(admin_api, "upload_to_storage", fake_upload)
    return calls


def upload(client, data, name="pic.png", **headers):
    from django.core.files.uploadedfile import SimpleUploadedFile

    return client.post(BASE + "images/", {"file": SimpleUploadedFile(name, data)}, **{**hub_headers(), **headers})


@pytest.mark.parametrize(("fmt", "ext"), [("PNG", "png"), ("JPEG", "jpg"), ("WEBP", "webp"), ("GIF", "gif")])
def test_image_upload_accepts_allowed_formats(client, uploads, fmt, ext):
    response = upload(client, image_bytes(fmt))
    assert response.status_code == 201, response.content
    (sent,) = uploads
    assert sent["bucket"] == BUCKET
    assert sent["filename"].startswith("site-content/") and sent["filename"].endswith(f".{ext}")
    assert sent["path"].endswith(sent["filename"].rsplit("/", 1)[1])
    assert len(sent["filename"]) == len("site-content/") + 32 + 1 + len(ext)
    assert response.json() == {"url": f"https://storage.googleapis.com/{BUCKET}/{sent['filename']}"}
    assert Image.open(BytesIO(sent["data"])).format == fmt


def test_image_upload_strips_metadata(client, uploads):
    exif = Image.Exif()
    exif[0x010E] = "secret description"
    exif[0x013B] = "Photographer Name"
    data = image_bytes("JPEG", exif=exif.tobytes())
    assert b"Photographer Name" in data
    assert upload(client, data, name="photo.jpg").status_code == 201
    cleaned = uploads[0]["data"]
    assert b"Photographer Name" not in cleaned and b"secret description" not in cleaned
    assert not Image.open(BytesIO(cleaned)).getexif()


def test_image_upload_keeps_gif_animation(client, uploads):
    frames = [Image.new("RGB", (4, 4), color) for color in ((255, 0, 0), (0, 255, 0), (0, 0, 255))]
    out = BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:], duration=100, loop=0, comment=b"hidden")
    assert Image.open(BytesIO(out.getvalue())).n_frames == 3
    assert upload(client, out.getvalue(), name="a.gif").status_code == 201
    result = Image.open(BytesIO(uploads[0]["data"]))
    assert result.n_frames == 3
    assert b"hidden" not in uploads[0]["data"]


def test_image_over_5mb_is_413(client, uploads):
    data = image_bytes() + b"\0" * (admin_api.IMAGE_MAX_BYTES + 1)
    response = upload(client, data)
    assert response.status_code == 413
    assert response.json()["error"] == "too_large"
    assert uploads == []


def test_file_just_over_limit_without_padding_is_413(client, uploads):
    from django.core.files.uploadedfile import SimpleUploadedFile

    big = SimpleUploadedFile("x.png", b"\0" * (admin_api.IMAGE_MAX_BYTES + 10))
    with mock.patch.object(admin_api, "MULTIPART_OVERHEAD_BYTES", 10**9):
        response = client.post(BASE + "images/", {"file": big}, **hub_headers())
    assert response.status_code == 413
    assert uploads == []


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "x.svg"),
        (b"\x89PNG\r\n\x1a\n" + b"garbage" * 20, "corrupt.png"),
        (b"plain text", "x.txt"),
        (image_bytes("BMP"), "x.bmp"),
        (image_bytes("TIFF"), "x.tiff"),
    ],
)
def test_bad_images_are_400(client, uploads, data, name):
    response = upload(client, data, name=name)
    assert response.status_code == 400
    assert list(response.json()["errors"]) == ["file"]
    assert uploads == []


def test_truncated_image_is_400(client, uploads):
    data = image_bytes("PNG", size=(64, 64))
    assert upload(client, data[: len(data) // 2]).status_code == 400
    assert uploads == []


def test_image_with_too_many_pixels_is_400(client, uploads):
    with mock.patch.object(admin_api, "IMAGE_MAX_PIXELS", 10):
        response = upload(client, image_bytes(size=(4, 3)))
    assert response.status_code == 400
    assert uploads == []


def test_animation_with_too_many_frames_is_400(client, uploads):
    frames = [Image.new("RGB", (4, 4), (i, 0, 0)) for i in range(5)]
    out = BytesIO()
    frames[0].save(out, format="GIF", save_all=True, append_images=frames[1:])
    with mock.patch.object(admin_api, "IMAGE_MAX_TOTAL_PIXELS", 40):
        response = upload(client, out.getvalue(), name="a.gif")
    assert response.status_code == 400
    assert uploads == []


def test_missing_file_field_is_400(client, uploads):
    response = client.post(BASE + "images/", {"other": "x"}, **hub_headers())
    assert response.json() == {"errors": {"file": ["Attach an image in the 'file' field."]}}


@pytest.mark.parametrize("value", [None, ""])
def test_unset_bucket_is_503(client, settings, uploads, value):
    settings.SITE_CONTENT_IMAGE_BUCKET = value
    response = upload(client, image_bytes())
    assert response.status_code == 503
    assert response.json() == {"error": "not_configured"}
    assert uploads == []


def test_storage_failure_is_502(client, monkeypatch):
    monkeypatch.setattr(admin_api, "upload_to_storage", mock.Mock(side_effect=RuntimeError("gcs down")))
    response = upload(client, image_bytes())
    assert response.status_code == 502
    assert response.json() == {"error": "upload_failed"}


def test_image_upload_requires_the_token(client, uploads):
    assert upload(client, image_bytes(), HTTP_AUTHORIZATION="").status_code == 401
    assert uploads == []


def test_default_uploader_goes_through_google_storage_manager(tmp_path):
    with mock.patch("sefaria.google_storage_manager.GoogleStorageManager.upload_file", return_value="u") as upload_file:
        assert admin_api.upload_to_storage("/tmp/x.png", "site-content/x.png", BUCKET) == "u"
    upload_file.assert_called_once_with("/tmp/x.png", "site-content/x.png", BUCKET)


# ---------------------------------------------------------------------------
# meta
# ---------------------------------------------------------------------------


def test_meta_lists_choices_from_the_models(client):
    response = call(client, "get", "meta/")
    assert response.status_code == 200
    meta = response.json()
    assert meta["kinds"] == [{"value": "banner", "label": "Banner"}, {"value": "modal", "label": "Modal"}]
    assert meta["show_to"][0]["value"] == "both_logged_in_and_logged_out"
    assert [c["value"] for c in meta["sidebar_show_to"]] == ["all", "loggedIn", "loggedOut"]
    assert len(meta["page_types"]) == 17 and meta["page_types"][0] == {"value": "all_pages", "label": "All pages"}
    assert {"value": "HR and Operations", "label": "HR and Operations"} in meta["departments"]
    assert [c["value"] for c in meta["button_positions"]] == ["above", "below"]
    assert [c["value"] for c in meta["country_modes"]] == ["all", "include", "exclude"]
    assert {"code": "IL", "name": "Israel"} in meta["countries"]
    assert [c["value"] for c in meta["locales"]] == ["en", "he"]
    assert meta["show_delay"] == {"default": 1, "min": 0, "max": 10}
    assert set(meta["collections"]) == set(BUILDERS)
    message_fields = {f["name"]: f for f in meta["collections"]["messages"]["fields"]}
    assert message_fields["internal_name"]["required"] is True
    assert message_fields["show_delay"]["max"] == 10
    locale_fields = {f["name"]: f for f in meta["collections"]["messages"]["locale_fields"]}
    assert locale_fields["text"]["required"] is True
    assert "call_to_action_locale_fields" in meta["collections"]["products"]
