import datetime
import os
from io import StringIO
from pathlib import Path

import pytest
from django.core import signing
from django.core.management import call_command
from django.test import Client

from library_assets import content, services
from library_assets.checks import content_origin
from library_assets.models import Asset, AssetVersion

from .helpers import page

pytestmark = pytest.mark.django_db


@pytest.fixture
def version(owner):
    services.save(owner.id, page())
    return AssetVersion.objects.select_related("asset").get()


def fetch(path, host="assets.example", method="get"):
    return getattr(Client(), method)(path, HTTP_HOST=host)


def test_a_file_is_served_sandboxed_with_no_network_and_no_cookies(version):
    response = fetch(f"/{version.pk}")
    assert response.status_code == 200
    assert response.content.decode() == page()
    policy = response["Content-Security-Policy"]
    assert "sandbox allow-scripts;" in policy
    assert "allow-same-origin" not in policy
    assert "default-src 'none'" in policy
    assert "connect-src" not in policy
    assert "frame-ancestors https://www.sefaria.org;" in policy
    assert response["X-Content-Type-Options"] == "nosniff"
    assert not response.cookies


def test_the_content_host_serves_nothing_else(version):
    for path in ("/", "/texts", "/api/assets", "/admin/", f"/{version.pk}/", f"/x/{version.pk}"):
        assert fetch(path).status_code == 404
    assert fetch(f"/{version.pk}", method="post").status_code == 405


@pytest.mark.parametrize("host", ["assets.example.", "assets.example:443", "ASSETS.example.:8000"])
def test_another_spelling_of_the_content_host_is_still_the_content_host(version, host):
    assert fetch("/texts", host=host).status_code == 404
    assert fetch(f"/{version.pk}", host=host).content.decode() == page()


@pytest.mark.parametrize(
    ("origin", "errors"),
    [
        ("", 0),
        ("https://assets.example", 0),
        ("assets.example", 1),
        ("https://sefaria.org", 1),
        ("https://assets.sefaria.org.il", 1),
    ],
)
def test_a_wrong_content_origin_stops_a_deploy(settings, origin, errors):
    settings.ASSETS_CONTENT_ORIGIN = origin
    assert len(content_origin(None)) == errors


def test_no_other_host_serves_a_file(version):
    assert fetch(f"/{version.pk}", host="voices.localhost:8000").content.decode() != page()


def test_without_an_origin_there_is_no_address(version, settings):
    settings.ASSETS_CONTENT_ORIGIN = ""
    assert content.content_url(version) is None


def test_a_private_file_needs_its_owners_fresh_grant(version, monkeypatch):
    Asset.objects.update(visibility="private")
    assert fetch(f"/{version.pk}").status_code == 404
    path = content.content_url(version, private=True).removeprefix("https://assets.example")
    response = fetch(path)
    assert response.status_code == 200
    assert response["Cache-Control"] == "private, no-store"
    assert fetch(path[:-1] + ("A" if path[-1] != "A" else "B")).status_code == 404
    other = signing.TimestampSigner(salt="library_assets.content").sign("another-version").partition(":")[2]
    assert fetch(f"/{version.pk}/{other}").status_code == 404
    monkeypatch.setattr(content, "GRANT_SECONDS", -1)
    assert fetch(path).status_code == 404


def test_a_taken_down_or_switched_off_file_is_gone(version, settings):
    Asset.objects.update(hidden=True)
    assert fetch(f"/{version.pk}").status_code == 404
    Asset.objects.update(hidden=False)
    settings.LIBRARY_ASSETS_ENABLED = False
    assert fetch(f"/{version.pk}").status_code == 404


def test_the_sweep_removes_only_old_files_without_a_row(version, settings):
    folder = Path(settings.ASSETS_DIR) / "assets" / "gone"
    folder.mkdir()
    old, young = folder / "old.html", folder / "young.html"
    kept = Path(settings.ASSETS_DIR) / version.storage_key
    long_ago = (datetime.datetime.now() - datetime.timedelta(days=3)).timestamp()
    for file in (old, young):
        file.write_text("x")
    for file in (old, kept):
        os.utime(file, (long_ago, long_ago))
    call_command("sweep_library_assets", stdout=StringIO())
    assert old.exists()
    call_command("sweep_library_assets", "--delete", stdout=StringIO())
    assert (old.exists(), young.exists(), kept.exists()) == (False, True, True)
