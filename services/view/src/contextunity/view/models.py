"""
ContextUnity — Core models for agents configuration.

NOTE: Execution data (AgentExecution, MemoryEvent, Trace) is now read
directly from contextunity.brain via BrainDataClient, not from Django DB.

Django DB is used only for:
- Agent configuration (permissions, allowed_tools, config)
- Local settings
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from contextunity.core.types import JsonDict
from django.db import models

# ═══════════════════════════════════════════════════════════════════
# AGENTS (Configuration Only)
# ═══════════════════════════════════════════════════════════════════


class Agent(models.Model):
    """Registered AI agent configuration in ContextUnity ecosystem.

    NOTE: Execution data (executions, events) is read from Brain,
    not from this table. This model stores configuration only.
    """

    class AgentStatus(models.TextChoices):
        """Status choices for an agent."""

        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ERROR = "error", "Error"
        OFFLINE = "offline", "Offline"

    if TYPE_CHECKING:
        agent_id: str
        agent_name: str
        agent_type: str
        status: str
        permissions: list[str]
        allowed_tools: list[str]
        denied_tools: list[str]
        tenant_id: str | None
        config: JsonDict
        last_activity: datetime | None
        error_count: int
        request_count: int
        created_at: datetime
        updated_at: datetime
    else:
        agent_id = models.CharField("Agent ID", max_length=255, unique=True, db_index=True)
        agent_name = models.CharField("Agent Name", max_length=255)
        agent_type = models.CharField("Type", max_length=100)  # dispatcher, sql_analytics, etc.
        status = models.CharField(
            "Status",
            max_length=20,
            choices=AgentStatus.choices,
            default=AgentStatus.ACTIVE,
            db_index=True,
        )

        # Permissions
        # e.g. ["router:execute", "brain:read"]
        permissions = models.JSONField("Permissions", default=list)
        allowed_tools = models.JSONField("Allowed Tools", default=list)  # ["*"] or specific list
        denied_tools = models.JSONField("Denied Tools", default=list)

        # Configuration
        tenant_id = models.CharField(
            "Tenant ID",
            max_length=255,
            null=True,
            blank=True,
            db_index=True,
        )
        config = models.JSONField("Configuration", default=dict)

        # Metadata (updated from Brain data)
        last_activity = models.DateTimeField("Last Activity", null=True, blank=True)
        error_count = models.IntegerField("Error Count", default=0)
        request_count = models.IntegerField("Request Count", default=0)

        created_at = models.DateTimeField("Created At", auto_now_add=True)
        updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        """Meta options for the Agent model."""

        db_table = "agents"
        verbose_name = "Agent"
        verbose_name_plural = "Agents"
        ordering = ["tenant_id", "agent_name"]

    def __str__(self) -> str:
        """Return a readable agent label."""
        return f"{self.agent_name} ({self.agent_id})"


# ═══════════════════════════════════════════════════════════════════
# NOTE: Execution Data Models Removed
# ═══════════════════════════════════════════════════════════════════
#
# The following models were removed because data is now read from Brain:
#
# - AgentExecution → Brain episodic_events (metadata.event_type = "agent_execution")
# - AgentEvent → Brain episodic_events (metadata.event_type = "agent_event")
# - MemoryEvent → Brain episodic_events (source_type = "episodic")
# - Trace → Brain episodic_events (metadata.trace_type = "trace")
# Use BrainDataClient to read this data:
#
#   from contextunity.view.data.brain_client import BrainDataClient
#
#   client = BrainDataClient(...)
#   executions = await client.get_agent_executions(...)
#   traces = await client.get_traces(...)
#
# ═══════════════════════════════════════════════════════════════════
