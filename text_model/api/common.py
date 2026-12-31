"""What every `/api/tm/` view shares: the JSON answer, the error model and the Postgres requirement."""

import functools
import json

from django.http import HttpResponse

from sefaria.system.exceptions import InputError


def tm_json(data, status=200, max_age=None):
    """The answer: compact UTF-8 JSON. `max_age` (seconds) marks an answer that public caches may keep."""
    response = HttpResponse(
        json.dumps(data, ensure_ascii=False, separators=(",", ":"), default=str),
        content_type="application/json; charset=utf-8",
        status=status,
    )
    if max_age is not None:
        response["Cache-Control"] = f"public, max-age={max_age}"
    return response


def tm_error(message, status=400, code=None, **extra):
    """An error answer: `{"error": message, "code": code, ...}`. `code` is a stable word a client can branch on."""
    return tm_json(
        {"error": message, "code": code or {404: "not_found", 400: "bad_request"}.get(status, "error"), **extra}, status
    )


class TmNotFound(InputError):
    """What the request names does not exist (404)."""


def tm_view(view):
    """A GET-only view of the text model: 405 for another method, 501 when the text model is not served from Postgres,
    404 for `TmNotFound` (and a book or ref that does not resolve), 400 for any other `InputError`."""

    @functools.wraps(view)
    def wrapper(request, *args, **kwargs):
        from sefaria.system.exceptions import BookNameError, PartialRefInputError
        from text_model.backend import storage_backend

        if request.method not in ("GET", "HEAD"):
            return tm_error("method not allowed", 405, "method_not_allowed")
        if storage_backend() != "postgres":
            return tm_error("the text model APIs need TEXT_STORAGE_BACKEND=postgres", 501, "not_on_postgres")
        try:
            return view(request, *args, **kwargs)
        except (TmNotFound, BookNameError, PartialRefInputError) as error:
            return tm_error(str(error), 404, "not_found")
        except InputError as error:
            return tm_error(str(error), 400, "bad_request")

    return wrapper


def flag(request, name, default=False):
    """A boolean query parameter: 1/true/yes."""
    value = request.GET.get(name)
    return default if value is None else value.lower() in ("1", "true", "yes")


def int_param(request, name, default, lo=None, hi=None):
    try:
        value = int(request.GET.get(name, default))
    except (TypeError, ValueError):
        msg = f"{name} must be an integer"
        raise InputError(msg) from None
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value
