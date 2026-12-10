from datetime import timedelta
from unittest import mock

import pytest
from django.core.cache import caches
from django.utils import timezone

from site_content import cache as content_cache
from site_content.cache import CONTENT_VERSION_KEY, bump_content_version, get_content_version
from site_content.models import JobPosting, Message, MessageLocale, Product, ProductCallToAction


def test_get_seeds_and_bump_increments():
    first = get_content_version()
    assert first == get_content_version()
    assert bump_content_version() == first + 1
    assert get_content_version() == first + 1


def test_bump_after_eviction_starts_above_previous_value():
    caches["default"].set(CONTENT_VERSION_KEY, 5, timeout=None)
    caches["default"].delete(CONTENT_VERSION_KEY)
    assert bump_content_version() > 5


def test_bump_logs_and_returns_none_when_cache_fails(caplog):
    broken = mock.Mock()
    broken.incr.side_effect = ConnectionError("redis down")
    with mock.patch.object(content_cache, "_cache", return_value=broken):
        assert bump_content_version() is None
    assert "could not bump content version" in caplog.text


@pytest.mark.django_db
def test_save_and_delete_bump_after_commit(django_capture_on_commit_callbacks):
    before = get_content_version()
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        job = JobPosting.objects.create(title="t", link="https://example.org")
    assert get_content_version() == before, "no bump before the transaction commits"
    assert callbacks
    for callback in callbacks:
        callback()
    after_save = get_content_version()
    assert after_save > before

    with django_capture_on_commit_callbacks(execute=True):
        job.delete()
    assert get_content_version() > after_save


@pytest.mark.django_db
def test_locale_and_child_rows_bump(django_capture_on_commit_callbacks):
    now = timezone.now()
    message = Message.objects.create(kind="modal", internal_name="n", start_at=now, end_at=now + timedelta(days=1))
    product = Product.objects.create(rank=1)
    for create in (
        lambda: MessageLocale.objects.create(message=message, locale="en", text="t"),
        lambda: ProductCallToAction.objects.create(product=product),
    ):
        before = get_content_version()
        with django_capture_on_commit_callbacks(execute=True):
            create()
        assert get_content_version() > before


@pytest.mark.django_db
def test_rolled_back_write_does_not_bump(django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=False) as callbacks:
        try:
            from django.db import transaction

            with transaction.atomic():
                JobPosting.objects.create(title="t", link="https://example.org")
                raise RuntimeError("abort")
        except RuntimeError:
            pass
    assert callbacks == []
