"""Listing work that follows a moderation change, run off the request.

A moderation save skips the Index "save" observers (the TOC one can take
longer than the gateway timeout). refresh_listing does that work afterwards:
it updates the TOC, where TocTree.update_title lists only approved books; an
approved book is indexed and its text queued for search, and any other book is
deleted from Elasticsearch, so a withdrawn or rejected book stops being found.
Last, it bans the book's cached URLs in Varnish once more.

The worker finds this module through TASK_PACKAGES in sefaria/celery_setup/app.py."""

from collections.abc import Callable

import structlog

from sefaria.celery_setup.app import app
from sefaria.celery_setup.config import CeleryQueue
from sefaria.community_books.statuses import CommunityBookStatus

logger = structlog.get_logger(__name__)


@app.task(name="community_books.refresh_listing", acks_late=True, ignore_result=True)
def refresh_listing(title: str) -> None:
    from sefaria.model import Index, library

    idx = Index().load({"title": title})
    if idx is None:
        logger.warning("Community book to refresh no longer exists", title=title)
        return
    # This process's cached Index may predate the moderation change.
    library.refresh_index_record_in_cache(idx)
    library.update_index_in_toc(idx)
    if idx.is_community_book:
        if idx.communityBook.get("status") == CommunityBookStatus.APPROVED:
            _index_for_search(idx)
        else:
            _remove_from_search(idx)
    _purge_cached_urls_again(title)


def _purge_cached_urls_again(title: str) -> None:
    """Ban the book's cached URLs once more, now that every process has had time to see the change.

    The moderation save bans them too, but a worker or server that had not yet noticed the new
    status (GenCache lets a peer lag by GENCACHE_CHECK_INTERVAL_SECONDS) could answer a request
    in between with the old status, and Varnish would keep that answer for a day."""
    from sefaria.community_books.service import purge_cached_urls

    purge_cached_urls(title)


def _index_for_search(idx) -> None:
    from sefaria.helper.search import process_index_save_in_book_search
    from sefaria.model import IndexQueue, VersionSet
    from sefaria.settings import SEARCH_INDEX_ON_SAVE

    process_index_save_in_book_search(idx)
    if not SEARCH_INDEX_ON_SAVE:
        return
    for version in VersionSet({"title": idx.title}):
        segments = []
        version.walk_thru_contents(lambda text, tref, he_tref, v: segments.append(tref) if text else None)
        for tref in segments:
            IndexQueue({"ref": tref, "lang": version.language, "version": version.versionTitle, "type": "ref"}).save()


def _remove_from_search(idx) -> None:
    """Take a book that is no longer approved out of Elasticsearch: its book doc and the doc of every segment."""
    from sefaria.model import VersionSet
    from sefaria.search import delete_book_doc, delete_version
    from sefaria.settings import SEARCH_INDEX_ON_SAVE

    if not SEARCH_INDEX_ON_SAVE:
        return
    delete_book_doc(idx.title)
    for version in VersionSet({"title": idx.title}):
        delete_version(idx, version.versionTitle, version.language)


def queue_refresh_listing(title: str, celery_enabled: bool | None = None, task: Callable = refresh_listing) -> None:
    """Send refresh_listing to the Celery tasks queue, or run it here when Celery is off."""
    if celery_enabled is None:
        from sefaria import settings

        celery_enabled = settings.CELERY_ENABLED
    if celery_enabled:
        task.apply_async(args=[title], queue=CeleryQueue.TASKS.value)
    else:
        task(title)
