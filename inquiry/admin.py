from django.contrib import admin
from .models import Edge, Node, Release, Source


class ContentAdmin(admin.ModelAdmin):
    exclude = ['reviewed_by', 'reviewed_at']
    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (not obj or obj.release.status == 'draft')
    def has_delete_permission(self, request, obj=None):
        return False
    def save_model(self, request, obj, form, change):
        # Editing invalidates prior review. Approval is a separate explicit action.
        obj.reviewed_by = obj.reviewed_at = None
        super().save_model(request, obj, form, change)


@admin.register(Release)
class ReleaseAdmin(admin.ModelAdmin):
    readonly_fields = ['status', 'published_at']
    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (not obj or obj.status == 'draft')
    def has_delete_permission(self, request, obj=None):
        return False


admin.site.register(Node, ContentAdmin)
admin.site.register(Source, ContentAdmin)
admin.site.register(Edge, ContentAdmin)
