"""Caller-facing community-book errors.

Each is an InputError carrying the HTTP status the API answers with and a fixed
message written for the user; exception text from lower layers is logged, never
returned."""

from sefaria.system.exceptions import InputError


class CommunityBookError(InputError):
    status = 400
    default_message = "Invalid request"

    def __init__(self, message: str | None = None):
        self.message = message or self.default_message
        super().__init__(self.message)


class InvalidRequest(CommunityBookError):
    pass


class NotAuthenticated(CommunityBookError):
    status = 401
    default_message = "Authentication required"


class Forbidden(CommunityBookError):
    status = 403
    default_message = "Forbidden"


class BookNotFound(CommunityBookError):
    status = 404
    default_message = "Book not found"


class MethodNotAllowed(CommunityBookError):
    status = 405
    default_message = "Method not allowed"


class TitleConflict(CommunityBookError):
    status = 409
    default_message = "A text with this title already exists."


class ConfirmInProgress(CommunityBookError):
    status = 409
    default_message = "This upload is already being confirmed"


class InvalidTransition(CommunityBookError):
    status = 409
    default_message = "This book cannot move to that status from its current one"


class RateLimited(CommunityBookError):
    status = 429
    default_message = "Too many submissions"


class PersistenceError(CommunityBookError):
    status = 500
    default_message = "Failed to save the book. Please try again."
