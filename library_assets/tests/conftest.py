import pytest
from django.contrib.auth.models import User


@pytest.fixture(autouse=True)
def assets_on(settings, tmp_path, monkeypatch):
    """Assets switched on, with files in a temporary folder and no profile lookups in Mongo."""
    settings.LIBRARY_ASSETS_ENABLED = True
    settings.ASSETS_BUCKET = ""
    settings.ASSETS_DIR = str(tmp_path / "store")
    settings.ASSETS_CONTENT_ORIGIN = "https://assets.example"
    settings.ASSETS_FRAME_ANCESTORS = ["https://www.sefaria.org"]
    monkeypatch.setattr(
        "sefaria.model.user_profile.public_user_data",
        lambda uid, **_: {"name": f"User {uid}", "profileUrl": f"/profile/user-{uid}"},
    )
    # The Mongo fixture has Genesis's structure but not its text, so the check that a verse exists has nothing to
    # read. Refs are still parsed and expanded by the real library.
    monkeypatch.setattr("api.ref_expand._missing_segments", _verse_past_40)


def _verse_past_40(segments, _sections):
    missing = [s.normal() for s in segments if s.sections[-1] > 40]
    return f"'{missing[0]}' does not exist." if missing else None


@pytest.fixture
def make_user(db):
    def make(name):
        return User.objects.create_user(username=f"{name}@example.org", email=f"{name}@example.org", password="x")

    return make


@pytest.fixture
def owner(make_user):
    return make_user("owner")


@pytest.fixture
def other(make_user):
    return make_user("other")
