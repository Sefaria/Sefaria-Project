import copy
from unittest.mock import patch

from sefaria.sheets import (
    DERIVED_OWNER_FIELDS,
    _annotate_owner_fields,
    _strip_derived_owner_fields,
    get_sheet,
    save_sheet,
)

ORIGINAL_AUTHOR = {
    "ownerName": "Original Author",
    "ownerImageUrl": "https://example.org/original-small.png",
    "ownerProfileUrl": "/profile/original-author",
    "ownerOrganization": "Original Org",
}
CURRENT_OWNER = {
    "name": "Current Owner",
    "profileUrl": "/profile/current-owner",
    "imageUrl": "https://example.org/current-small.png",
    "organization": "Current Org",
}


def _stored_copied_sheet():
    """A sheet document as stored for a copy: owned by user 2, but still carrying user 1's author details."""
    return {
        "id": 10,
        "owner": 2,
        "title": "Copy",
        "status": "unlisted",
        "sources": [],
        "views": 1,
        "dateCreated": "2023-07-07T16:36:59.081661",
        "dateModified": "2026-12-14T17:23:33.865012",
        "via": 1,
        "viaOwner": 1,
        **ORIGINAL_AUTHOR,
    }


def _run_save_sheet(client_sheet, existing=None):
    """Runs save_sheet against a mocked db. Returns (returned sheet, document written to the db)."""
    with (
        patch("sefaria.sheets.db") as db,
        patch("sefaria.sheets.public_user_data", return_value=CURRENT_OWNER),
        patch("sefaria.sheets.get_sheet_language", return_value="english"),
        patch("sefaria.sheets.SEARCH_INDEX_ON_SAVE", False),
    ):
        written = {}

        def snapshot(*args):
            # Copy at write time, like a real database would: save_sheet adds the live author fields to the
            # returned dict after writing.
            written.update(copy.deepcopy(args[-1]))

        db.sheets.find_one.return_value = existing
        db.sheets.find().sort().limit().clone.return_value = []
        db.sheets.insert_one.side_effect = snapshot
        db.sheets.find_one_and_replace.side_effect = snapshot
        returned = save_sheet(client_sheet, 2)
    return returned, written


class Test_derived_owner_field_helpers:
    def test_strip_removes_every_derived_field_and_keeps_the_rest(self):
        sheet = {"id": 1, "owner": 2, "title": "t", **ORIGINAL_AUTHOR}
        assert _strip_derived_owner_fields(sheet) == {"id": 1, "owner": 2, "title": "t"}

    def test_strip_ignores_missing_fields(self):
        assert _strip_derived_owner_fields({"id": 1}) == {"id": 1}

    def test_annotate_skips_a_sheet_without_an_owner(self):
        with patch("sefaria.sheets.public_user_data") as pud:
            assert _annotate_owner_fields({"id": 1}) == {"id": 1}
        pud.assert_not_called()

    def test_annotate_uses_the_current_owner_profile(self):
        with patch("sefaria.sheets.public_user_data", return_value=CURRENT_OWNER) as pud:
            sheet = _annotate_owner_fields({"owner": 2, **ORIGINAL_AUTHOR})
        pud.assert_called_once_with(2)
        assert sheet["ownerName"] == "Current Owner"
        assert sheet["ownerProfileUrl"] == "/profile/current-owner"
        assert sheet["ownerImageUrl"] == "https://example.org/current-small.png"
        assert sheet["ownerOrganization"] == "Current Org"


class Test_get_sheet_returns_live_author_details:
    def test_raw_sheet_gets_the_current_owner_not_stored_values(self):
        with (
            patch("sefaria.sheets.db") as db,
            patch("sefaria.sheets.public_user_data", return_value=CURRENT_OWNER),
            patch("sefaria.sheets.CollectionSet", return_value=[]),
            patch("sefaria.sheets.add_langs_to_topics", return_value=[]),
        ):
            db.sheets.find_one.return_value = {**_stored_copied_sheet(), "_id": "abc"}
            sheet = get_sheet(10)
        assert sheet["ownerName"] == "Current Owner"
        assert sheet["ownerProfileUrl"] == "/profile/current-owner"
        assert sheet["ownerImageUrl"] == "https://example.org/current-small.png"
        assert sheet["ownerOrganization"] == "Current Org"


class Test_save_sheet_does_not_store_author_details:
    def test_updating_a_sheet_cleans_stale_stored_fields_and_returns_the_current_owner(self):
        existing = _stored_copied_sheet()
        client_sheet = {
            "id": 10,
            "lastModified": existing["dateModified"],
            "title": "Copy",
            "status": "unlisted",
            "sources": [],
            "options": {},
        }
        returned, written = _run_save_sheet(client_sheet, existing=existing)
        for field in DERIVED_OWNER_FIELDS:
            assert field not in written, f"{field} was written to the db"
        assert written["via"] == 1 and written["viaOwner"] == 1
        assert returned["ownerName"] == "Current Owner"
        assert returned["ownerProfileUrl"] == "/profile/current-owner"
        assert returned["ownerImageUrl"] == "https://example.org/current-small.png"
        assert returned["ownerOrganization"] == "Current Org"

    def test_author_details_sent_by_the_client_are_not_stored(self):
        existing = _stored_copied_sheet()
        client_sheet = {
            "id": 10,
            "lastModified": existing["dateModified"],
            "title": "Copy",
            "status": "unlisted",
            "sources": [],
            "options": {},
            **ORIGINAL_AUTHOR,
        }
        _, written = _run_save_sheet(client_sheet, existing=existing)
        for field in DERIVED_OWNER_FIELDS:
            assert field not in written

    def test_copying_a_sheet_does_not_keep_the_original_authors_details(self):
        client_sheet = {
            "title": "Copy",
            "status": "unlisted",
            "sources": [],
            "options": {},
            "via": 1,
            "viaOwner": 1,
            **ORIGINAL_AUTHOR,
        }
        returned, written = _run_save_sheet(client_sheet, existing=None)
        for field in DERIVED_OWNER_FIELDS:
            assert field not in written
        assert returned["ownerName"] == "Current Owner"

    def test_a_save_conflict_returns_the_current_owner_not_the_stored_details(self):
        existing = _stored_copied_sheet()
        client_sheet = {"id": 10, "lastModified": "2020-01-01T00:00:00", "title": "Copy", "status": "unlisted"}
        with (
            patch("sefaria.sheets.db") as db,
            patch("sefaria.sheets.public_user_data", return_value=CURRENT_OWNER),
        ):
            db.sheets.find_one.return_value = existing
            returned = save_sheet(client_sheet, 2)
        assert returned["error"] == "Sheet updated."
        db.sheets.find_one_and_replace.assert_not_called()
        db.sheets.insert_one.assert_not_called()
        assert returned["ownerName"] == "Current Owner"
        assert returned["ownerProfileUrl"] == "/profile/current-owner"
        assert returned["ownerImageUrl"] == "https://example.org/current-small.png"
        assert returned["ownerOrganization"] == "Current Org"

    def test_a_topics_change_reloads_the_stored_sheet_and_still_returns_the_current_owner(self):
        existing = _stored_copied_sheet()
        client_sheet = {
            "id": 10,
            "lastModified": existing["dateModified"],
            "title": "Copy",
            "status": "unlisted",
            "sources": [],
            "options": {},
            "topics": [{"slug": "legacy", "asTyped": "Legacy"}],
        }
        with (
            patch("sefaria.sheets.db") as db,
            patch("sefaria.sheets.public_user_data", return_value=CURRENT_OWNER),
            patch("sefaria.sheets.get_sheet_language", return_value="english"),
            patch("sefaria.sheets.SEARCH_INDEX_ON_SAVE", False),
            patch("sefaria.sheets.update_sheet_topics"),
        ):
            # the second find_one is the reload after update_sheet_topics: it returns the raw stored document
            db.sheets.find_one.side_effect = [existing, _stored_copied_sheet()]
            returned = save_sheet(client_sheet, 2)
        assert returned["ownerName"] == "Current Owner"
        assert returned["ownerProfileUrl"] == "/profile/current-owner"
        assert returned["ownerImageUrl"] == "https://example.org/current-small.png"
        assert returned["ownerOrganization"] == "Current Org"
