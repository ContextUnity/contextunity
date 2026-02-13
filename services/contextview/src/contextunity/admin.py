"""Django admin configuration for ContextUnity."""

from django.contrib import admin

from src.contextunity.models import Agent


@admin.register(Agent)
class AgentAdmin(admin.ModelAdmin):
    """Admin interface for Agent configuration."""

    list_display = [
        "agent_id",
        "agent_name",
        "service",
        "agent_type",
        "status",
        "tenant_id",
        "last_activity",
        "error_count",
        "request_count",
    ]
    list_filter = ["service", "agent_type", "status", "tenant_id"]
    search_fields = ["agent_id", "agent_name", "service"]
    readonly_fields = [
        "created_at",
        "updated_at",
        "last_activity",
        "error_count",
        "request_count",
    ]

    fieldsets = (
        (
            "Basic Information",
            {
                "fields": ("agent_id", "agent_name", "service", "agent_type", "status"),
            },
        ),
        (
            "Permissions",
            {
                "fields": ("permissions", "allowed_tools", "denied_tools"),
            },
        ),
        (
            "Configuration",
            {
                "fields": ("tenant_id", "config"),
            },
        ),
        (
            "Metadata",
            {
                "fields": ("last_activity", "error_count", "request_count"),
            },
        ),
        (
            "Timestamps",
            {
                "fields": ("created_at", "updated_at"),
            },
        ),
    )


# NOTE: Execution data models (AgentExecution, MemoryEvent, Trace, ServiceHealth, MemoryStats)
# were removed because data is now read from Brain via BrainDataClient.
#
# For execution data, use Dashboard views that read via BrainDataClient.
