from django.apps import AppConfig


class SiteContentConfig(AppConfig):
    name = "site_content"
    verbose_name = "Site content (banners, modals, sidebar ads, team, jobs, products)"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import signals

        signals.connect()
