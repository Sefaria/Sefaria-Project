"""Saving, listing and publishing assets. The views only translate these to HTTP."""

import datetime
import hashlib
import uuid

import structlog
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import F, Max, Q
from django.utils import timezone

from . import refs as asset_refs
from .content import content_url
from .manifest import AssetInvalid, problem, read_manifest
from .models import Asset, AssetRef, AssetSave, AssetVersion, VerifiedAuthor, Visibility
from .storage import StorageUnavailable, get_store, storage_key

logger = structlog.get_logger(__name__)

LIST_LIMIT = 200
SIDEBAR_LIMIT = 50


class AssetError(Exception):
    """A refusal with a stable code, for a caller that did nothing wrong with the file itself."""

    def __init__(self, status, code, message):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def not_found():
    return AssetError(404, "asset.not_found", "There is no such asset.")


# ── Answers ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def _iso(moment):
    return moment.isoformat() if moment else None


def _id(value):
    return str(value) if value else None


def is_verified(user_id):
    return VerifiedAuthor.objects.filter(user_id=user_id).exists()


def _author(user_id, verified):
    from sefaria.model.user_profile import public_user_data

    data = public_user_data(user_id)
    return {"name": data["name"], "profileId": None, "profileUrl": data["profileUrl"], "verified": verified}


def version_answer(version, asset):
    return {
        "id": str(version.pk),
        "n": version.n,
        "sha256": version.sha256,
        "bytes": version.bytes,
        "createdAt": _iso(version.created_at),
        "contentUrl": content_url(version, private=asset.visibility == Visibility.PRIVATE),
    }


def asset_answer(asset, *, viewer_id=None):
    """One asset in full. Only what its owner may know is added for the owner."""
    versions = asset.versions.defer("manifest").order_by("n")
    current = asset.current_version
    answer = {
        "id": str(asset.pk),
        "title": asset.title,
        "description": asset.description,
        "lang": asset.lang or None,
        "sourceUrl": asset.source_url or None,
        "author": _author(asset.owner_id, is_verified(asset.owner_id)),
        "visibility": asset.visibility,
        "currentVersionId": _id(asset.current_version_id),
        "sidebarVersionId": _id(asset.sidebar_version_id),
        "versions": [version_answer(v, asset) for v in versions],
        "manifest": current.manifest if current else None,
        "createdAt": _iso(asset.created_at),
        "updatedAt": _iso(asset.updated_at),
    }
    if viewer_id == asset.owner_id:
        answer["hidden"] = asset.hidden
    return answer


# ── Saving ───────────────────────────────────────────────────────────────────────────────────────────────────────────


def _file_bytes(html):
    try:
        data = html.encode("utf-8")
    except UnicodeEncodeError:
        raise AssetInvalid([problem("file.encoding", "The file has characters that are not valid text.")]) from None
    if len(data) > settings.ASSETS_MAX_BYTES:
        message = (
            f"The file is {len(data):,} bytes; the limit is {settings.ASSETS_MAX_BYTES:,}. "
            "Make it smaller (fewer or smaller embedded images and media), then save again."
        )
        raise AssetInvalid([problem("size.too_large", message)])
    return data


def _day_ago():
    return timezone.now() - datetime.timedelta(days=1)


def _check_daily_limit(user_id):
    saved = AssetSave.objects.filter(user_id=user_id, created_at__gt=_day_ago()).count()
    if saved >= settings.ASSETS_DAILY_LIMIT:
        message = f"You have saved {saved} assets in the last day, which is the limit. Try again tomorrow."
        raise AssetError(429, "asset.daily_limit", message)


def _unchanged(user_id, asset_id, sha256):
    """The caller's asset whose current version already is this file, so that a retried save is safe."""
    same = Asset.objects.filter(owner_id=user_id, current_version__sha256=sha256)
    if asset_id:
        same = same.filter(pk=asset_id)
    return same.select_related("current_version").order_by("-updated_at").first()


def _saved(asset, version, *, created, unchanged):
    return {
        "asset": asset_answer(asset, viewer_id=asset.owner_id),
        "version": version_answer(version, asset),
        "created": created,
        "unchanged": unchanged,
        "firstRef": version.manifest["refs"][0]["ref"],
    }


def save(user_id, html, *, asset_id=None, source_url=None, dry_run=False):
    """
    Save a file as a new asset, or as the next version of one of the user's assets. A dry run makes every check
    and stores nothing.
    """
    data = _file_bytes(html)
    sha256 = hashlib.sha256(data).hexdigest()
    if asset_id and not Asset.objects.filter(pk=asset_id, owner_id=user_id).exists():
        raise not_found()
    same = _unchanged(user_id, asset_id, sha256)
    if same:
        manifest = same.current_version.manifest
    else:
        _check_daily_limit(user_id)  # before the refs, which are the costly part
        manifest = asset_refs.expand_manifest(read_manifest(html))
    if dry_run:
        return {
            "dryRun": True,
            "manifest": manifest,
            "bytes": len(data),
            "sha256": sha256,
            "firstRef": manifest["refs"][0]["ref"],
        }
    if same:
        return _saved(same, same.current_version, created=False, unchanged=True)

    # The file goes first and has its own key, so a row never points at a missing file and a failure below
    # can remove it without touching another version.
    new_asset_id, version_id = asset_id or uuid.uuid4(), uuid.uuid4()
    key = storage_key(new_asset_id, version_id)
    store = get_store()
    store.put(key, data)
    kept = False
    try:
        with transaction.atomic():
            # One save at a time for a user: a parallel save cannot pass the limit or repeat a version number.
            get_user_model().objects.select_for_update().get(pk=user_id)
            same = _unchanged(user_id, asset_id, sha256)
            if same:
                return _saved(same, same.current_version, created=False, unchanged=True)
            _check_daily_limit(user_id)
            if asset_id:
                asset = Asset.objects.select_for_update().filter(pk=asset_id, owner_id=user_id).first()
                if not asset:
                    raise not_found()
            else:
                asset = Asset(pk=new_asset_id, owner_id=user_id)
            asset.title = manifest["title"]
            asset.description = manifest["description"]
            asset.lang = manifest.get("lang", "")
            if source_url is not None:
                asset.source_url = source_url
            asset.save()
            version = AssetVersion.objects.create(
                pk=version_id,
                asset=asset,
                n=(asset.versions.aggregate(last=Max("n"))["last"] or 0) + 1,
                sha256=sha256,
                storage_key=key,
                bytes=len(data),
                manifest=manifest,
                declared_refs=[r["ref"] for r in manifest["refs"]],
            )
            asset.current_version = version
            asset.save()
            AssetSave.objects.filter(user_id=user_id, created_at__lte=_day_ago()).delete()
            AssetSave.objects.create(user_id=user_id, created_at=timezone.now())
            answer = _saved(asset, version, created=not asset_id, unchanged=False)
        kept = True
        return answer
    finally:
        if not kept:
            try:
                store.delete(key)
            except StorageUnavailable:
                logger.error("library_asset_file_not_deleted", key=key)


# ── Reading ──────────────────────────────────────────────────────────────────────────────────────────────────────────


def get_asset(asset_id, *, viewer_id=None):
    """An asset its viewer may see: the owner's own, or one that is neither private nor taken down."""
    asset = Asset.objects.select_related("owner").filter(pk=asset_id).first()
    if not asset:
        raise not_found()
    if viewer_id != asset.owner_id and (
        asset.hidden or asset.visibility == Visibility.PRIVATE or not asset.owner.is_active
    ):
        raise not_found()
    return asset


def list_for_user(owner_id, *, viewer_id=None):
    """A profile's assets, newest first: all of them for their owner, the public ones for anyone else."""
    assets = Asset.objects.filter(owner_id=owner_id, owner__is_active=True, current_version__isnull=False)
    mine = viewer_id == owner_id
    if not mine:
        assets = assets.filter(visibility=Visibility.PUBLIC, hidden=False)
    rows = []
    for asset in assets.annotate(declared_refs=F("current_version__declared_refs")).order_by("-updated_at", "pk")[
        :LIST_LIMIT
    ]:
        row = {
            "id": str(asset.pk),
            "title": asset.title,
            "description": asset.description,
            "refs": asset.declared_refs,
            "updatedAt": _iso(asset.updated_at),
        }
        if mine:
            row |= {
                "visibility": asset.visibility,
                "hidden": asset.hidden,
                "inSidebar": asset.sidebar_version_id is not None,
                "sidebarIsCurrent": asset.sidebar_version_id == asset.current_version_id,
            }
        rows.append(row)
    answer = {"assets": rows}
    if mine:
        answer["verified"] = is_verified(owner_id)
    return answer


def assets_for_ref(ref):
    """The reader's sidebar: assets listed there by verified authors that cover a segment of this section or segment."""
    here = AssetRef.objects.filter(Q(segment_ref=ref) | Q(section_ref=ref))
    assets = (
        Asset.objects.filter(
            pk__in=here.values("asset_id"),
            hidden=False,
            visibility=Visibility.PUBLIC,
            sidebar_version__isnull=False,
            owner__is_active=True,
            owner__verified_asset_author__isnull=False,
        )
        .annotate(
            declared_refs=F("sidebar_version__declared_refs"),
            listed_title=F("sidebar_version__manifest__title"),
            listed_description=F("sidebar_version__manifest__description"),
        )
        .order_by("-sidebar_at", "pk")[:SIDEBAR_LIMIT]
    )
    found = {
        asset.pk: {
            "id": str(asset.pk),
            "title": asset.listed_title,
            "description": asset.listed_description,
            "author": _author(asset.owner_id, verified=True),
            "anchorRefs": [],
            "refs": asset.declared_refs,
            "versionId": str(asset.sidebar_version_id),
            "contentUrl": content_url(AssetVersion(pk=asset.sidebar_version_id)),
        }
        for asset in assets
    }
    anchors = here.filter(asset_id__in=found).order_by("position").values_list("asset_id", "segment_ref")
    for asset_id, segment in anchors:
        found[asset_id]["anchorRefs"].append(segment)
    return {"ref": ref, "assets": list(found.values())}


# ── The owner's changes ──────────────────────────────────────────────────────────────────────────────────────────────


def _list_in_sidebar(asset):
    version = asset.current_version
    segments = {}
    for declared in version.manifest["refs"]:
        for segment in declared["segmentRefs"]:
            segments.setdefault(segment, asset_refs.section_of(segment, declared["sectionRefs"]))
    asset.refs.all().delete()
    AssetRef.objects.bulk_create(
        [
            AssetRef(asset=asset, segment_ref=segment, section_ref=section, position=position)
            for position, (segment, section) in enumerate(segments.items())
        ],
        batch_size=500,
    )
    asset.sidebar_version, asset.sidebar_at = version, timezone.now()


def _take_out_of_sidebar(asset):
    asset.refs.all().delete()
    asset.sidebar_version, asset.sidebar_at = None, None


@transaction.atomic
def update(user_id, asset_id, *, visibility=None, sidebar=None):
    """Change who can see an asset, and whether its current version is in the reader's sidebar."""
    asset = Asset.objects.select_for_update().filter(pk=asset_id, owner_id=user_id).first()
    if not asset:
        raise not_found()
    if visibility is not None:
        asset.visibility = visibility
    if sidebar:
        if not is_verified(user_id):
            message = "Only verified authors can show an asset in the reader's sidebar."
            raise AssetError(403, "asset.not_verified", message)
        if asset.visibility != Visibility.PUBLIC:
            raise AssetError(409, "asset.not_public", "Make the asset public before showing it in the sidebar.")
        _list_in_sidebar(asset)
    elif asset.sidebar_version_id and (sidebar is False or asset.visibility != Visibility.PUBLIC):
        _take_out_of_sidebar(asset)
    asset.save()
    return asset


@transaction.atomic
def delete(user_id, asset_id):
    # Locked, so that a save of a new version either comes first or finds no asset.
    asset = Asset.objects.select_for_update().filter(pk=asset_id, owner_id=user_id).first()
    if not asset:
        raise not_found()
    asset.delete()
