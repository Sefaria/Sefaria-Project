from django.apps import AppConfig


class LibraryAssetsConfig(AppConfig):
    name = "library_assets"
    verbose_name = "Library assets"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self):
        from . import checks, signals  # noqa: F401
