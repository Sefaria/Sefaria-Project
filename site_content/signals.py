from django.db.models.signals import post_delete, post_save

from .cache import bump_content_version_on_commit


def content_models():
    from . import models

    return [
        models.Message,
        models.MessageLocale,
        models.SidebarAd,
        models.SidebarAdLocale,
        models.TeamMember,
        models.TeamMemberLocale,
        models.JobPosting,
        models.Product,
        models.ProductLocale,
        models.ProductCallToAction,
        models.ProductCallToActionLocale,
    ]


def _bump(sender, **kwargs):
    if kwargs.get("raw"):
        return
    bump_content_version_on_commit()


def connect():
    for model in content_models():
        label = model._meta.label_lower
        post_save.connect(_bump, sender=model, dispatch_uid=f"site_content_bump_save_{label}")
        post_delete.connect(_bump, sender=model, dispatch_uid=f"site_content_bump_delete_{label}")
