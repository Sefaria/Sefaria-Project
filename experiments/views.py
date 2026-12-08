"""
The HTTP endpoints of Reader Experiments. Routes are in experiments/urls.py; see experiments/README.md.
"""

from __future__ import annotations

from datetime import datetime

from django.http import JsonResponse
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET

from experiments import access, live
from experiments.models import Status, is_valid_slug
from sefaria.helper import reader_choice

PUBLIC_MAX_AGE_SECONDS = 60


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _pair(experiment, field: str) -> dict:
    return {"en": getattr(experiment, f"{field}_en"), "he": getattr(experiment, f"{field}_he")}


def _item(user, experiment, listed: bool) -> dict:
    can_enter, reason = access.may_enter(user, experiment)
    if not listed:
        # Named by ?slug= but not in this viewer's catalogue (paused, retired, graduated): the reason, and no catalogue field at all.
        return {
            "slug": experiment.slug,
            "listed": False,
            "can_enter": can_enter,
            "reason": reason,
            "enrolled": False,
            "voted": False,
        }
    return {
        "slug": experiment.slug,
        "title": _pair(experiment, "title"),
        "pitch": _pair(experiment, "pitch"),
        "description": _pair(experiment, "description"),
        "data_notice": _pair(experiment, "data_notice"),
        "image_url": experiment.image_url or None,
        "owner": {"name": experiment.owner_name},  # owner_email is never public
        "status": experiment.status,
        "requires_signin": experiment.requires_signin,
        "stores_data": experiment.stores_data,
        "start_path": experiment.start_path or None,
        "kind": experiment.kind,
        "live_at": _iso(experiment.live_at),
        "ends_at": _iso(experiment.ends_at),
        "listed": True,
        "can_enter": can_enter,
        "reason": reason,
        "enrolled": False,  # phase 1
        "voted": False,  # phase 2
        "stats": None,  # phase 2
    }


def _newest_first(experiment):
    # live_at descending, rows without one last, then by slug (trending order comes in phase 2)
    live_at = experiment.live_at
    return (live_at is None, -(live_at.timestamp()) if live_at else 0, experiment.slug)


@require_GET
def catalogue(request):
    """
    GET /api/experiments[?slug=<slug>] -- the experiments this viewer may see.

    Every viewer gets the live experiments; staff also get drafts. ``?slug=`` adds that one experiment even when it is not listed
    for this viewer and is not a draft (paused, retired, graduated), as a short item with ``listed: false``, ``can_enter`` and
    ``reason`` and no catalogue field (no title), so the client can tell a try-link's visitor it cannot be entered. For a viewer who
    may not see drafts, a draft is indistinguishable from an unknown or malformed slug: nothing is added.

    Returns 200 { experiments: [...], disabled } -- disabled: the experiments kill switch or the new reader's is on.
    Cache-Control: no-store with ``?slug=`` (the active experiment's check: a pause must reach the reader within the server's
    TTL, never from a shared cache) or for a signed-in viewer (private); public, max-age=60 for the signed-out list. Vary: Cookie.
    """
    user = request.user
    rows = sorted(live.all_experiments(), key=_newest_first)
    items = [_item(user, e, True) for e in rows if access.visible(user, e)]

    slug = request.GET.get("slug", "")
    if is_valid_slug(slug) and not any(item["slug"] == slug for item in items):
        named = live.get(slug)
        if named is not None and named.status != Status.DRAFT:
            items.append(_item(user, named, False))

    disabled = reader_choice.next_disabled() or live.experiments_disabled()
    response = JsonResponse({"experiments": items, "disabled": disabled})
    if user.is_authenticated:
        response["Cache-Control"] = "private, no-store"
    elif slug:
        response["Cache-Control"] = "no-store"
    else:
        response["Cache-Control"] = f"public, max-age={PUBLIC_MAX_AGE_SECONDS}"
    patch_vary_headers(response, ("Cookie",))
    return response
