"""Refs of assets: checking and expanding them on save, and rewriting them when a book is renamed."""

import re

import structlog
from django.conf import settings
from django.db import transaction

from .manifest import AssetInvalid, problem

logger = structlog.get_logger(__name__)


def expand_manifest(manifest):
    """
    The manifest as stored: each ref in Sefaria's normal form, with the sections and segments it covers.
    What the author left out stays out: the reader's schema takes a missing lang or label, but not null.
    """
    from api.ref_expand import expand_ref

    problems, refs, segments = [], {}, 0
    for declared in manifest["refs"]:
        found = expand_ref(declared["ref"])
        if not found["ok"]:
            problems.append(problem("ref.invalid", found["error"], declared["ref"]))
        elif not found["segmentRefs"]:
            message = f'"{declared["ref"]}" covers no text. Name a section, a segment or a range of segments.'
            problems.append(problem("ref.invalid", message, declared["ref"]))
        elif found["ref"] not in refs:  # a ref declared twice is kept once
            # The sum, not the distinct segments: overlapping refs each store their own list. Checked at every step,
            # so that a file cannot make the server expand a hundred books.
            segments += len(found["segmentRefs"])
            if segments > settings.ASSETS_MAX_SEGMENTS:
                message = (
                    f"Together the refs cover more than {settings.ASSETS_MAX_SEGMENTS} segments, which is the limit. "
                    "Declare only the passages the page is about."
                )
                raise AssetInvalid([problem("refs.too_broad", message)])
            refs[found["ref"]] = {
                "ref": found["ref"],
                "heRef": found["heRef"],
                **({"label": declared["label"]} if declared["label"] else {}),
                "sourceRef": declared["ref"],
                "sectionRefs": found["sectionRefs"],
                "segmentRefs": found["segmentRefs"],
            }
    if problems:
        raise AssetInvalid(problems)
    return {
        "v": 1,
        "title": manifest["title"],
        "description": manifest["description"],
        **({"lang": manifest["lang"]} if manifest["lang"] else {}),
        "refs": list(refs.values()),
    }


def section_of(segment, section_refs):
    """
    The section a segment belongs to: the longest declared section it starts with. "Genesis 1:1" is in "Genesis 1",
    and "Pesach Haggadah, Kadesh 5", whose text has no chapters, is in "Pesach Haggadah, Kadesh".
    """
    found = [s for s in section_refs if segment == s or segment.startswith((f"{s}:", f"{s} "))]
    return max(found, key=len) if found else segment.rpartition(":")[0] or segment


def rename_book(old, new):
    """
    Rewrite the refs of a renamed book. "Genesis" matches "Genesis 1:1" and "Genesis, Introduction 2", but not
    "Genesis Rabbah 1:1". The file itself is not changed: Sefaria still reads its old ref through the book's old title.
    """
    from .models import AssetRef, AssetVersion

    pattern = re.compile(rf"^{re.escape(old)}(?=$|,| \d)")

    def fix(ref):
        return pattern.sub(lambda _: new, ref)

    with transaction.atomic():
        rows = []
        for row in AssetRef.objects.filter(segment_ref__startswith=old).iterator():
            before = (row.segment_ref, row.section_ref)
            row.segment_ref, row.section_ref = fix(row.segment_ref), fix(row.section_ref)
            if (row.segment_ref, row.section_ref) != before:
                rows.append(row)
        AssetRef.objects.bulk_update(rows, ["segment_ref", "section_ref"], batch_size=500)
        changed = 0
        for version in AssetVersion.objects.only("id", "manifest").iterator():
            refs = [
                {
                    **r,
                    "ref": fix(r["ref"]),
                    "sectionRefs": [fix(s) for s in r["sectionRefs"]],
                    "segmentRefs": [fix(s) for s in r["segmentRefs"]],
                }
                for r in version.manifest["refs"]
            ]
            if refs != version.manifest["refs"]:
                AssetVersion.objects.filter(pk=version.pk).update(
                    manifest={**version.manifest, "refs": refs}, declared_refs=[r["ref"] for r in refs]
                )
                changed += 1
    logger.info("library_assets_book_renamed", refs=len(rows), versions=changed)


def process_index_title_change(_index, **kwargs):
    """
    Listener for a book's rename (sefaria/model/dependencies.py). By now the texts are renamed and other listeners
    are still to run, so a failure here is logged, not raised. `rename_book_in_library_assets` repeats it.
    """
    try:
        rename_book(kwargs["old"], kwargs["new"])
    except Exception:
        logger.exception("library_assets_book_rename_failed", old=kwargs["old"], new=kwargs["new"])
