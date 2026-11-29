"""Django admin: the emergency edit path when the hub is down. Normal editing happens in the hub."""

from django.contrib import admin
from django.db import transaction

from .choices import ChangeAction
from .models import (
    ContentChange,
    JobPosting,
    Message,
    MessageLocale,
    Product,
    ProductCallToAction,
    ProductCallToActionLocale,
    ProductLocale,
    SidebarAd,
    SidebarAdLocale,
    TeamMember,
    TeamMemberLocale,
)
from .serializers import serialize_item

CONTENT_READONLY_FIELDS = ("id", "strapi_document_id", "version", "created_at", "updated_at", "updated_by")


class AuditedContentAdmin(admin.ModelAdmin):
    """Stamps `updated_by` and writes a ContentChange row for every admin save or delete."""

    readonly_fields = CONTENT_READONLY_FIELDS
    list_filter = ("enabled",)

    def save_model(self, request, obj, form, change):
        obj.updated_by = getattr(request.user, "email", "") or ""
        obj._audit_before = None
        if change:
            obj._audit_before = serialize_item(type(obj).objects.get(pk=obj.pk))
        super().save_model(request, obj, form, change)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        obj = form.instance
        ContentChange.record(
            actor=getattr(request.user, "email", ""),
            action=ChangeAction.UPDATE if change else ChangeAction.CREATE,
            instance=obj,
            before=getattr(obj, "_audit_before", None),
            after=serialize_item(type(obj).objects.get(pk=obj.pk)),
        )

    def delete_model(self, request, obj):
        with transaction.atomic():
            ContentChange.record(
                actor=getattr(request.user, "email", ""),
                action=ChangeAction.DELETE,
                instance=obj,
                before=serialize_item(obj),
            )
            super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        for obj in queryset:
            self.delete_model(request, obj)


class MessageLocaleInline(admin.StackedInline):
    model = MessageLocale
    extra = 0
    max_num = 2


@admin.register(Message)
class MessageAdmin(AuditedContentAdmin):
    inlines = [MessageLocaleInline]
    list_display = ("internal_name", "kind", "enabled", "start_at", "end_at", "updated_at")
    list_filter = ("kind", "enabled")
    search_fields = ("internal_name", "strapi_document_id")
    date_hierarchy = "start_at"


class SidebarAdLocaleInline(admin.StackedInline):
    model = SidebarAdLocale
    extra = 0
    max_num = 2


@admin.register(SidebarAd)
class SidebarAdAdmin(AuditedContentAdmin):
    inlines = [SidebarAdLocaleInline]
    list_display = ("internal_campaign_id", "enabled", "page_type", "start_at", "end_at", "updated_at")
    list_filter = ("enabled", "page_type")
    search_fields = ("internal_campaign_id", "keywords", "strapi_document_id")


class TeamMemberLocaleInline(admin.TabularInline):
    model = TeamMemberLocale
    extra = 0
    max_num = 2


@admin.register(TeamMember)
class TeamMemberAdmin(AuditedContentAdmin):
    inlines = [TeamMemberLocaleInline]
    list_display = ("__str__", "is_board_member", "enabled", "sort_order")
    list_filter = ("enabled", "is_board_member")
    search_fields = ("locales__name",)


@admin.register(JobPosting)
class JobPostingAdmin(AuditedContentAdmin):
    list_display = ("title", "department", "enabled", "start_at", "end_at")
    list_filter = ("enabled", "department")
    search_fields = ("title",)


class ProductLocaleInline(admin.StackedInline):
    model = ProductLocale
    extra = 0
    max_num = 2


class ProductCallToActionInline(admin.TabularInline):
    model = ProductCallToAction
    extra = 0
    show_change_link = True
    readonly_fields = ("strapi_document_id",)


@admin.register(Product)
class ProductAdmin(AuditedContentAdmin):
    inlines = [ProductLocaleInline, ProductCallToActionInline]
    list_display = ("__str__", "rank", "enabled", "updated_at")
    search_fields = ("locales__title",)


class ProductCallToActionLocaleInline(admin.TabularInline):
    model = ProductCallToActionLocale
    extra = 0
    max_num = 2


@admin.register(ProductCallToAction)
class ProductCallToActionAdmin(admin.ModelAdmin):
    inlines = [ProductCallToActionLocaleInline]
    list_display = ("__str__", "product", "sort_order")
    readonly_fields = ("id", "strapi_document_id")


@admin.register(ContentChange)
class ContentChangeAdmin(admin.ModelAdmin):
    list_display = ("at", "actor", "action", "model", "object_id", "request_id")
    list_filter = ("action", "model")
    search_fields = ("actor", "object_id", "request_id")
    readonly_fields = ("at", "actor", "action", "model", "object_id", "before", "after", "request_id")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
