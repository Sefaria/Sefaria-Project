"""
POST /api/wiki/refs/check -- the Wiki for Torah asks which refs are real and what they cover.

The wiki keeps no library: it checks a finding's sources here when they are saved, and resolves the
passage someone looks up. The contract is the wiki's (its app/src/lib/core-refs.ts).

Request:  {"refs": ["Genesis 1:1-2", "Nothing 9:9"]}   -- 1 to 100
Response: {"results": [
              {"ref", "valid": true, "normal", "segments": [...], "book", "division"},
              {"ref", "valid": false}, ...]}           -- one per ref, in the order asked
400 when the body is wrong. 503 when a ref could not be checked, so the wiki asks again instead of
marking a good source as wrong.

Read-only, anonymous and CSRF-exempt, like /api/refs/expand, whose answers these are.
"""

from __future__ import annotations

import json

import structlog
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from api.ref_expand import expand
from sefaria.model.text import Ref
from sefaria.system.exceptions import InputError

logger = structlog.get_logger(__name__)

MAX_REFS = 100


def _check(tref: str) -> dict:
    try:
        expanded = expand(tref)
    except (InputError, IndexError):  # Ref() raises IndexError on some malformed refs
        return {"ref": tref, "valid": False}
    # A section with no text (common in commentaries) covers nothing, and the wiki takes no valid ref without segments.
    if not expanded["ok"] or not expanded["segmentRefs"]:
        return {"ref": tref, "valid": False}
    index = Ref(expanded["ref"]).index
    return {
        "ref": tref,
        "valid": True,
        "normal": expanded["ref"],
        "segments": expanded["segmentRefs"],
        "book": index.title,
        # The narrowest category: "Torah" for Genesis, "Seder Zeraim" for Berakhot.
        "division": index.categories[-1],
    }


@csrf_exempt
@require_POST
def refs_check(request):
    try:
        body = json.loads(request.body or b"null")
    except (ValueError, UnicodeDecodeError):
        body = None
    refs = body.get("refs") if isinstance(body, dict) else None
    if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_REFS or not all(isinstance(r, str) for r in refs):
        return JsonResponse({"error": f"Body must be a JSON object with a `refs` list of 1 to {MAX_REFS}."}, status=400)
    try:
        return JsonResponse({"results": [_check(tref) for tref in refs]})
    except Exception as error:
        logger.warning("wiki_refs_check_failed", error_type=type(error).__name__)
        return JsonResponse({"error": "refs_unavailable"}, status=503)
