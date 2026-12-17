from types import SimpleNamespace

import pytest
from django.contrib import admin
from django.test import RequestFactory

from site_content.models import ContentChange, JobPosting, Message, Product, SidebarAd, TeamMember

pytestmark = pytest.mark.django_db


def admin_request():
    request = RequestFactory().post("/admin/")
    request.user = SimpleNamespace(email="staff@sefaria.org", is_active=True, is_staff=True)
    return request


class StubForm:
    def __init__(self, instance):
        self.instance = instance

    def save_m2m(self):
        pass


def test_every_model_is_registered():
    for model in (Message, SidebarAd, TeamMember, JobPosting, Product, ContentChange):
        assert admin.site.is_registered(model), model


def test_content_change_admin_is_read_only():
    model_admin = admin.site._registry[ContentChange]
    request = admin_request()
    assert not model_admin.has_add_permission(request)
    assert not model_admin.has_change_permission(request)
    assert not model_admin.has_delete_permission(request)


def test_admin_save_stamps_user_and_records_changes():
    model_admin = admin.site._registry[JobPosting]
    request = admin_request()
    job = JobPosting(title="Engineer", link="https://example.org/j")
    model_admin.save_model(request, job, form=None, change=False)
    model_admin.save_related(request, StubForm(job), formsets=[], change=False)
    assert job.updated_by == "staff@sefaria.org"
    created = ContentChange.objects.get(action="create")
    assert (created.actor, created.model, created.object_id) == ("staff@sefaria.org", "jobposting", str(job.pk))
    assert created.before is None
    assert created.after["title"] == "Engineer"

    job.title = "Senior Engineer"
    model_admin.save_model(request, job, form=None, change=True)
    model_admin.save_related(request, StubForm(job), formsets=[], change=True)
    updated = ContentChange.objects.get(action="update")
    assert updated.before["title"] == "Engineer"
    assert updated.after["title"] == "Senior Engineer"
    assert updated.after["version"] == 2

    model_admin.delete_model(request, job)
    deleted = ContentChange.objects.get(action="delete")
    assert deleted.before["title"] == "Senior Engineer"
    assert not JobPosting.objects.exists()
