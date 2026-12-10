"""The email that tells the Powered by Sefaria team a project is waiting for review."""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse

from powered_by.models import ApiProject

logger = logging.getLogger(__name__)


def admin_change_path(request, profile_id):
    """
    The listing's admin page. The admin is mounted as `<ADMIN_PATH>/?`, so reverse() leaves out the slash after
    the admin path; it is put back here. The request's own URLconf, since this runs after commit.
    """
    urlconf = getattr(request, "urlconf", None)
    index = reverse("admin:index", urlconf=urlconf)
    change = reverse("admin:powered_by_project_change", args=[profile_id], urlconf=urlconf)
    return index.rstrip("/") + "/" + change[len(index) :].lstrip("/")


def submission_context(request, api_project, submitted_at):
    profile = api_project.profile
    contact_email = api_project.contact_email
    return {
        "project_name": profile.project_name,
        "submitter_name": profile.creator,
        "submitter_email": profile.creator_email,
        "contact_email": contact_email if contact_email and contact_email != profile.creator_email else "",
        "organization": profile.organization,
        "project_link": profile.project_link,
        "admin_url": request.build_absolute_uri(admin_change_path(request, profile.pk)),
        "submitted_at": submitted_at,
    }


def send_submission_email(request, api_project_id, submitted_at):
    """
    Sends one email to settings.POWERED_BY_SUBMISSION_EMAIL. Runs after the submission is saved, so a failure is
    logged and never reaches the submitter.
    """
    recipient = getattr(settings, "POWERED_BY_SUBMISSION_EMAIL", "")
    if not recipient:
        return
    try:
        api_project = ApiProject.objects.select_related("profile").get(pk=api_project_id)
        context = submission_context(request, api_project, submitted_at)
        # Header values must be one line; a project name can carry newlines.
        subject = " ".join(render_to_string("developer/powered_by_submission_subject.txt", context).split())
        message = EmailMultiAlternatives(
            subject,
            render_to_string("developer/powered_by_submission_message.txt", context),
            None,
            [recipient],
            reply_to=[context["submitter_email"]] if context["submitter_email"] else None,
        )
        message.attach_alternative(
            render_to_string("developer/powered_by_submission_message.html", context), "text/html"
        )
        message.track_clicks = False  # the admin and project links must not go through Mandrill's click redirect
        message.send()
    except Exception:
        logger.exception("Powered by submission email failed for API project %s", api_project_id)
