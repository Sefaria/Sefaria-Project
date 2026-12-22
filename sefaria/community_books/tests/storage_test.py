import re
from io import BytesIO
from types import SimpleNamespace
from unittest import mock

import pytest

from sefaria.community_books import storage
from sefaria.community_books.storage import (
    GcsStorage,
    LocalFilesystemStorage,
    StorageConfigError,
    StoredFile,
    generate_path,
    get_storage,
)


class TestGeneratePath:
    def test_uses_user_id_and_token_only(self):
        assert generate_path(7, token_factory=lambda: "abc123") == "uploads/7/abc123.docx"

    def test_default_names_are_unique_hex(self):
        first, second = generate_path(7), generate_path(7)
        assert first != second
        assert re.fullmatch(r"uploads/7/[0-9a-f]{32}\.docx", first)


class TestLocalFilesystemStorage:
    def test_save_then_open_round_trips_bytes(self, tmp_path):
        backend = LocalFilesystemStorage(tmp_path)
        stored = backend.save(BytesIO(b"docx bytes"), "uploads/7/abc.docx")
        assert stored == StoredFile(path="uploads/7/abc.docx", url=(tmp_path / "uploads/7/abc.docx").resolve().as_uri())
        assert backend.open("uploads/7/abc.docx").read() == b"docx bytes"

    def test_save_reads_from_the_start_of_the_file(self, tmp_path):
        backend = LocalFilesystemStorage(tmp_path)
        file_obj = BytesIO(b"whole file")
        file_obj.read(5)
        backend.save(file_obj, "uploads/1/x.docx")
        assert (tmp_path / "uploads/1/x.docx").read_bytes() == b"whole file"

    def test_save_outside_root_rejected_and_writes_nothing(self, tmp_path):
        root = tmp_path / "root"
        backend = LocalFilesystemStorage(root)
        with pytest.raises(ValueError, match="escapes the storage root"):
            backend.save(BytesIO(b"x"), "../escape.docx")
        assert not (tmp_path / "escape.docx").exists()

    def test_open_outside_root_rejected(self, tmp_path):
        (tmp_path / "secret.txt").write_bytes(b"secret")
        backend = LocalFilesystemStorage(tmp_path / "root")
        with pytest.raises(ValueError, match="escapes the storage root"):
            backend.open("../secret.txt")


class TestGcsStorage:
    def test_save_uploads_to_bucket_under_given_path(self):
        file_obj = BytesIO(b"x")
        with mock.patch.object(
            storage.GoogleStorageManager, "upload_file", return_value="https://gcs/bucket/p.docx"
        ) as upload:
            stored = GcsStorage("bucket").save(file_obj, "uploads/1/p.docx")
        upload.assert_called_once_with(file_obj, "uploads/1/p.docx", "bucket")
        assert stored == StoredFile(path="uploads/1/p.docx", url="https://gcs/bucket/p.docx")

    def test_open_downloads_from_bucket(self):
        with mock.patch.object(storage.GoogleStorageManager, "get_filename", return_value=BytesIO(b"data")) as get:
            assert GcsStorage("bucket").open("uploads/1/p.docx").read() == b"data"
        get.assert_called_once_with("uploads/1/p.docx", "bucket")


class TestGetStorage:
    def test_default_is_gcs_on_community_books_bucket(self):
        backend = get_storage(SimpleNamespace())
        assert isinstance(backend, GcsStorage)
        assert backend.bucket_name == storage.GoogleStorageManager.COMMUNITY_BOOKS_BUCKET

    def test_local_backend_uses_configured_root(self, tmp_path):
        backend = get_storage(SimpleNamespace(COMMUNITY_BOOKS_STORAGE="local", COMMUNITY_BOOKS_LOCAL_ROOT=tmp_path))
        assert isinstance(backend, LocalFilesystemStorage)
        assert backend.root == tmp_path.resolve()

    def test_unknown_backend_rejected(self):
        with pytest.raises(StorageConfigError, match="'s3'"):
            get_storage(SimpleNamespace(COMMUNITY_BOOKS_STORAGE="s3"))
