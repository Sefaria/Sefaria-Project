"""
The HMAC signature on every server-to-server request between Sefaria and Sefaria Social, both ways:

    X-Sefaria-Signature: sha256=<lowercase hex HMAC-SHA256(secret, raw body bytes)>

Sefaria signs what it sends Social (the user.deleted webhook, USER_DELETED_WEBHOOK_SECRET); Social
signs what it sends to /api/social/internal/* (SOCIAL_INTERNAL_SECRET). A receiver checks the
signature over the raw bytes, in constant time, before parsing anything.
"""

from __future__ import annotations

import hashlib
import hmac

SIGNATURE_HEADER = "X-Sefaria-Signature"
SIGNATURE_PREFIX = "sha256="


def sign_body(secret: str, body: bytes) -> str:
    """The X-Sefaria-Signature header value for `body`."""
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return SIGNATURE_PREFIX + digest


def signature_ok(secret: str, body: bytes, given: str | None) -> bool:
    if not given:
        return False
    expected = sign_body(secret, body)
    return hmac.compare_digest(expected.encode("ascii"), given.strip().encode("ascii", "ignore"))
