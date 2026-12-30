"""
Where the HTML files live: a private GCS bucket (ASSETS_BUCKET), or a folder (ASSETS_DIR) for development and
tests. With neither set nothing can be saved, so a misconfigured server never keeps files on a pod's own disk.
"""

import datetime
from pathlib import Path

from django.conf import settings
from django.utils import timezone

PREFIX = "assets/"


class StorageUnavailable(Exception):  # noqa: N818
    """The store is not set up, or did not answer."""


class FolderStore:
    def __init__(self, root):
        self.root = Path(root)

    def put(self, key, data):
        path = self.root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get(self, key):
        try:
            return (self.root / key).read_bytes()
        except FileNotFoundError:
            return None

    def delete(self, key):
        (self.root / key).unlink(missing_ok=True)

    def keys_and_times(self):
        for path in (self.root / PREFIX).rglob("*.html"):
            changed = datetime.datetime.fromtimestamp(path.stat().st_mtime, tz=datetime.UTC)
            yield path.relative_to(self.root).as_posix(), changed


class BucketStore:
    def __init__(self, name):
        self.name = name

    def _bucket(self):
        from sefaria.google_storage_manager import GoogleStorageManager

        return GoogleStorageManager.get_bucket(self.name)

    def _call(self, action):
        try:
            return action(self._bucket())
        except Exception as error:
            message = f"asset bucket: {type(error).__name__}"
            raise StorageUnavailable(message) from error

    def put(self, key, data):
        self._call(lambda bucket: bucket.blob(key).upload_from_string(data, content_type="text/html; charset=utf-8"))

    def get(self, key):
        from google.cloud.exceptions import NotFound

        def read(bucket):
            try:
                return bucket.blob(key).download_as_bytes()
            except NotFound:
                return None

        return self._call(read)

    def delete(self, key):
        from google.cloud.exceptions import NotFound

        def remove(bucket):
            try:
                bucket.blob(key).delete()
            except NotFound:
                pass  # already gone

        self._call(remove)

    def keys_and_times(self):
        blobs = self._call(lambda bucket: list(bucket.list_blobs(prefix=PREFIX)))
        for blob in blobs:
            yield blob.name, blob.updated or timezone.now()


def get_store():
    if settings.ASSETS_BUCKET:
        return BucketStore(settings.ASSETS_BUCKET)
    if settings.ASSETS_DIR:
        return FolderStore(settings.ASSETS_DIR)
    message = "neither ASSETS_BUCKET nor ASSETS_DIR is set"
    raise StorageUnavailable(message)


def storage_key(asset_id, version_id):
    return f"{PREFIX}{asset_id}/{version_id}.html"
