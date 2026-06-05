"""Django admin configuration for ContextUnity."""

from django.contrib import admin

from contextunity.view.models import Agent
from contextunity.view.typing import TypedModelAdmin


@admin.register(Agent)
class AgentAdmin(TypedModelAdmin[Agent]):
    """Admin interface for Agent configuration."""

    list_display = [
        "agent_id",
        "agent_name",
        "agent_type",
        "status",
        "tenant_id",
        "last_activity",
        "error_count",
        "request_count",
    ]
    list_filter = ["agent_type", "status", "tenant_id"]
    search_fields = ["agent_id", "agent_name", "tenant_id"]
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
                "fields": ("agent_id", "agent_name", "agent_type", "status"),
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
