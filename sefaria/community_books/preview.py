"""Read an unapproved community book: for its uploader and for moderators only.

The cached text and index APIs answer 404 for a book that is not approved, to
every caller (see service.is_community_book_publicly_readable). This module
backs the one uncached route that lets the uploader and moderators read such a
book: GET /api/community-books/<title>/preview?ref=<ref>. It answers with the
index in the /api/v2/index shape and the text in the /api/v3/texts shape.

Every refusal before access is granted is the same BookNotFound, whether the
caller is anonymous, another user, the title does not exist or the book is
already approved (approved books are read through the public APIs). So the
route says nothing about which titles exist."""

from collections.abc import Callable
from dataclasses import dataclass

from sefaria.community_books.errors import BookNotFound, InvalidRequest
from sefaria.community_books.service import MAX_TITLE_LENGTH, can_preview_community_book
from sefaria.system.exceptions import InputError


@dataclass(frozen=True)
class PreviewRequest:
    title: str
    ref: str | None = None
    versions: tuple[str, ...] = ()
    fill_in_missing_segments: bool = False
    return_format: str = "default"


@dataclass(frozen=True)
class CommunityBookPreview:
    """repository.load(title) returns the Index or None. read_index(idx) returns
    the /api/v2/index body; resolve_ref(tref) returns a Ref or raises InputError;
    read_text(oref, request) returns the /api/v3/texts body."""

    repository: object
    settings: object
    read_index: Callable
    resolve_ref: Callable
    read_text: Callable

    def read(self, user, request: PreviewRequest) -> dict:
        idx = self._load_previewable(user, request.title)
        return {
            "index": self.read_index(idx),
            "text": self._read_text(idx, request) if request.ref else None,
        }

    def _load_previewable(self, user, title: str):
        if not title or len(title) > MAX_TITLE_LENGTH:
            raise BookNotFound
        idx = self.repository.load(title)
        if idx is None or not can_preview_community_book(idx, user, self.settings):
            raise BookNotFound
        return idx

    def _read_text(self, idx, request: PreviewRequest) -> dict:
        try:
            oref = self.resolve_ref(request.ref)
        except InputError as e:
            raise InvalidRequest("Invalid ref") from e
        if oref.index.title != idx.title:
            raise InvalidRequest("The ref is not in this book")
        return self.read_text(oref, request)
