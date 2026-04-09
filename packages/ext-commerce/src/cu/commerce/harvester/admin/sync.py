from django.contrib import admin

from ..models import HoroshopProductSyncStatus, HoroshopSyncConfig, HoroshopSyncLog


@admin.register(HoroshopSyncConfig)
class HoroshopSyncConfigAdmin(admin.ModelAdmin):
    list_display = ["id", "enabled", "dry_run", "last_sync_at", "incremental_mode"]
    actions = ["run_manual_push"]

    def has_add_permission(self, request):
        if self.model.objects.exists():
            return False
        return super().has_add_permission(request)

    @admin.action(description="Запустити Push (якщо увімкнено)")
    def run_manual_push(self, request, queryset):
        import sys

        sys.path.append("/home/oleksii/Projects/cu-projects/traverse")
        from connectors.push_products import push_to_horoshop

        for config in queryset:
            try:
                push_to_horoshop(config.id, trigger="manual_admin")
                self.message_user(request, f"Push triggered for config {config.id}")
            except Exception as e:
                self.message_user(request, f"Error triggering push for {config.id}: {e}", level="ERROR")


@admin.register(HoroshopSyncLog)
class HoroshopSyncLogAdmin(admin.ModelAdmin):
    list_display = ["status", "started_at", "products_pushed", "products_errored", "triggered_by"]
    readonly_fields = [
        "status",
        "started_at",
        "finished_at",
        "products_pushed",
        "products_created",
        "products_updated",
        "products_errored",
        "errors",
        "sync_config_snapshot",
        "api_responses",
    ]


@admin.register(HoroshopProductSyncStatus)
class HoroshopProductSyncStatusAdmin(admin.ModelAdmin):
    list_display = ["product", "last_push_status", "exclude_from_sync", "last_pushed_at"]
    search_fields = ["product__upc", "product__title"]
    list_filter = ["last_push_status", "exclude_from_sync"]
