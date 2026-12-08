from django.contrib import admin

from .models import Deployment, Site


class DeploymentInline(admin.TabularInline):
    model = Deployment
    fields = ("id", "status", "created_by", "created_at", "file_count", "size_bytes", "error")
    readonly_fields = fields
    extra = 0
    can_delete = False
    show_change_link = True

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Site)
class SiteAdmin(admin.ModelAdmin):
    list_display = ("slug", "owner", "active_deployment", "created_at")
    search_fields = ("slug", "owner__username", "owner__email")
    readonly_fields = ("active_deployment", "created_at")
    inlines = (DeploymentInline,)


@admin.register(Deployment)
class DeploymentAdmin(admin.ModelAdmin):
    list_display = ("id", "site", "status", "created_by", "created_at", "file_count", "size_bytes")
    list_filter = ("status",)
    search_fields = ("site__slug", "created_by__username")
    readonly_fields = tuple(f.name for f in Deployment._meta.fields)

    def has_add_permission(self, request):
        return False
