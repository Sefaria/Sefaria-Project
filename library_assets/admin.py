from django.contrib import admin

from .models import Asset, VerifiedAuthor


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    """Staff look at assets and take them down (`hidden`). Everything else is the owner's."""

    list_display = ("title", "owner", "visibility", "hidden", "sidebar_at", "updated_at")
    list_filter = ("visibility", "hidden")
    search_fields = ("title", "owner__email", "=id")
    list_select_related = ("owner",)
    actions = ("take_down", "restore")
    fields = ("id", "owner", "title", "description", "source_url", "visibility", "hidden", "created_at", "updated_at")
    readonly_fields = tuple(f for f in fields if f != "hidden")

    def has_add_permission(self, _request):
        return False

    @admin.action(description="Take down the selected assets", permissions=["change"])
    def take_down(self, _request, queryset):
        queryset.update(hidden=True)

    @admin.action(description="Restore the selected assets", permissions=["change"])
    def restore(self, _request, queryset):
        queryset.update(hidden=False)


@admin.register(VerifiedAuthor)
class VerifiedAuthorAdmin(admin.ModelAdmin):
    list_display = ("user", "verified_at", "verified_by")
    raw_id_fields = ("user",)
    search_fields = ("user__email",)
    list_select_related = ("user", "verified_by")

    def save_model(self, request, obj, form, change):
        if not change:
            obj.verified_by = request.user
        super().save_model(request, obj, form, change)
