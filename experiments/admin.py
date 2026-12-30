from django.contrib import admin

from .models import Experiment


@admin.register(Experiment)
class ExperimentAdmin(admin.ModelAdmin):
    list_display = ("slug", "status", "kind", "live_at", "ends_at", "updated_at")
    list_filter = ("status", "kind", "requires_signin", "stores_data")
    search_fields = ("slug", "title_en", "title_he", "owner_name")
    ordering = ("slug",)
    readonly_fields = ("created_at", "updated_at")

    fieldsets = (
        (None, {"fields": ("slug", "status", "kind", "requires_signin", "stores_data", "start_path")}),
        ("Card", {"fields": ("title_en", "title_he", "pitch_en", "pitch_he", "image_url")}),
        ("Confirmation sheet", {"fields": ("description_en", "description_he", "data_notice_en", "data_notice_he")}),
        ("Owner", {"fields": ("owner_name", "owner_email")}),
        ("Dates", {"fields": ("live_at", "review_at", "ends_at", "created_at", "updated_at")}),
    )
