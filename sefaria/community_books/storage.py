"""Where uploaded community-book files are kept between upload and confirm.

COMMUNITY_BOOKS_STORAGE picks the backend: "gcs" (default) stores in the
COMMUNITY_BOOKS_BUCKET bucket, "local" stores under COMMUNITY_BOOKS_LOCAL_ROOT
(for development and e2e runs without GCS credentials). Files are always stored
under a generated name, never the uploader's filename."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Protocol

from sefaria.google_storage_manager import GoogleStorageManager

GCS_BACKEND = "gcs"
LOCAL_BACKEND = "local"
DEFAULT_LOCAL_ROOT = "/tmp/community-books"


class StorageConfigError(Exception):
    pass


@dataclass(frozen=True)
class StoredFile:
    path: str
    url: str


class CommunityBookStorage(Protocol):
    def save(self, file_obj, path: str) -> StoredFile: ...

    def open(self, path: str): ...


def generate_path(user_id: int, token_factory: Callable[[], str] = lambda: uuid.uuid4().hex) -> str:
    return f"uploads/{int(user_id)}/{token_factory()}.docx"


class GcsStorage:
    def __init__(self, bucket_name: str):
        self.bucket_name = bucket_name

    def save(self, file_obj, path: str) -> StoredFile:
        url = GoogleStorageManager.upload_file(file_obj, path, self.bucket_name)
        return StoredFile(path=path, url=url)

    def open(self, path: str):
        return GoogleStorageManager.get_filename(path, self.bucket_name)


class LocalFilesystemStorage:
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _resolve(self, path: str) -> Path:
        target = (self.root / path).resolve()
        if not target.is_relative_to(self.root):
            raise ValueError(f"Path escapes the storage root: {path}")
        return target

    def save(self, file_obj, path: str) -> StoredFile:
        target = self._resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        file_obj.seek(0)
        target.write_bytes(file_obj.read())
        return StoredFile(path=path, url=target.as_uri())

    def open(self, path: str):
        return BytesIO(self._resolve(path).read_bytes())


def get_storage(settings=None) -> CommunityBookStorage:
    if settings is None:
        from django.conf import settings
    backend = getattr(settings, "COMMUNITY_BOOKS_STORAGE", GCS_BACKEND)
    if backend == GCS_BACKEND:
        return GcsStorage(GoogleStorageManager.COMMUNITY_BOOKS_BUCKET)
    if backend == LOCAL_BACKEND:
        return LocalFilesystemStorage(getattr(settings, "COMMUNITY_BOOKS_LOCAL_ROOT", DEFAULT_LOCAL_ROOT))
    raise StorageConfigError(f"Unknown COMMUNITY_BOOKS_STORAGE backend: {backend!r}")
