"""
A read-back mailbox for end-to-end tests: keeps a copy of emails sent to test addresses so a test
on a staging deployment can open the link inside them.

Off unless TEST_MAILBOX_ENABLED is on, TEST_MAILBOX_TOKEN is set and TEST_MAILBOX_ADDRESS_REGEX
compiles. Only addresses the regex matches in full are kept, for TEST_MAILBOX_TTL_SECONDS, in the
default cache. Every pod sees the copy only when that cache is shared, which is Redis on our
deployments; with a per-process cache (locmem, filebased, dummy) the copy is kept but the endpoint
on another pod never finds it. Mail still goes out through the configured backend; this only keeps
a copy.
"""

import functools
import hashlib
import hmac
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.http import Http404, HttpResponseNotAllowed
from django.utils import timezone
from django.views.decorators.cache import never_cache

from sefaria.client.util import jsonResponse

logger = logging.getLogger(__name__)

TOKEN_HEADER = "X-Test-Mailbox-Token"
CACHE_KEY_PREFIX = "e2e-mailbox:"
LINK_PATTERN = re.compile(r"https?://[^\s<>\"']+")
MAX_ADDRESS_LENGTH = 254


@functools.lru_cache(maxsize=4)
def _compile(pattern):
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error:
        logger.error("TEST_MAILBOX_ADDRESS_REGEX does not compile; the test mailbox is off")
        return None


def _address_pattern():
    pattern = getattr(settings, "TEST_MAILBOX_ADDRESS_REGEX", "")
    return _compile(pattern) if pattern else None


def enabled():
    return bool(
        getattr(settings, "TEST_MAILBOX_ENABLED", False)
        and getattr(settings, "TEST_MAILBOX_TOKEN", None)
        and _address_pattern()
    )


def is_test_address(address):
    pattern = _address_pattern()
    if not (pattern and address) or len(address) > MAX_ADDRESS_LENGTH:
        return False
    return bool(pattern.fullmatch(address.strip()))


def _key(address):
    return CACHE_KEY_PREFIX + hashlib.sha256(address.strip().lower().encode()).hexdigest()


def links_in(text):
    return [link.rstrip(".,;:)]") for link in LINK_PATTERN.findall(text or "")]


@functools.lru_cache(maxsize=1)
def _warn_if_cache_is_not_shared():
    backend = settings.CACHES.get("default", {}).get("BACKEND", "")
    if "redis" not in backend.lower():
        logger.warning("The test mailbox keeps copies in a %s cache, which other pods cannot read", backend)


def record(recipients, subject, body):
    """Keep a copy of a sent email for each test address among the recipients. Never raises."""
    if not enabled():
        return
    try:
        _warn_if_cache_is_not_shared()
        message = {
            "subject": subject,
            "sent_at": timezone.now().isoformat(),
            "links": links_in(body),
            "body": body,
        }
        timeout = getattr(settings, "TEST_MAILBOX_TTL_SECONDS", 60 * 60)
        for address in recipients:
            if is_test_address(address):
                cache.set(_key(address), {"to": address, **message}, timeout)
    except Exception:
        logger.exception("Could not keep a test mailbox copy")


def _authorized(request):
    expected = getattr(settings, "TEST_MAILBOX_TOKEN", None) or ""
    given = request.headers.get(TOKEN_HEADER) or ""
    return bool(expected) and hmac.compare_digest(given.encode(), expected.encode())


@never_cache
def latest_api(request):
    """
    The latest email kept for ?to=<address>. A mailbox that is off, a wrong token or a non-test address
    all get the site's plain 404, so the endpoint does not reveal that it exists; only an authorized
    request for an empty mailbox gets the JSON 404. A caller polling with a wrong token therefore waits
    out its whole timeout. The method is checked after the token, so a mailbox that is off is a 404 to
    every method.
    """
    if not enabled() or not _authorized(request):
        raise Http404
    if request.method != "GET":
        return HttpResponseNotAllowed(["GET"])
    address = request.GET.get("to", "")
    if not is_test_address(address):
        raise Http404
    message = cache.get(_key(address))
    if message is None:
        return jsonResponse({"error": "No message for this address yet."}, status=404)
    return jsonResponse(message)
