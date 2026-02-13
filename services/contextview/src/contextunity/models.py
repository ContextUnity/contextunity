"""
ContextUnity — Core models for agents configuration.

NOTE: Execution data (AgentExecution, MemoryEvent, Trace) тепер читається
напряму з ContextBrain через BrainDataClient, а не з Django DB.

Django DB використовується тільки для:
- Agent configuration (permissions, allowed_tools, config)
- Локальних налаштувань
"""

from django.db import models
from django.utils import timezone


# ═══════════════════════════════════════════════════════════════════
# AGENTS (Configuration Only)
# ═══════════════════════════════════════════════════════════════════


class Agent(models.Model):
    """Registered AI agent configuration in ContextUnity ecosystem.

    NOTE: Execution data (executions, events) тепер читається з Brain,
    не з цієї таблиці. Ця модель зберігає тільки конфігурацію.
    """

    class AgentStatus(models.TextChoices):
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        ERROR = "error", "Error"
        OFFLINE = "offline", "Offline"

    agent_id = models.CharField("Agent ID", max_length=255, unique=True, db_index=True)
    agent_name = models.CharField("Agent Name", max_length=255)
    service = models.CharField("Service", max_length=100)  # router, worker, commerce, etc.
    agent_type = models.CharField("Type", max_length=100)  # dispatcher, gardener, matcher, etc.
    status = models.CharField(
        "Status",
        max_length=20,
        choices=AgentStatus.choices,
        default=AgentStatus.ACTIVE,
        db_index=True,
    )
    
    # Permissions
    permissions = models.JSONField("Permissions", default=list)  # ["router:execute", "brain:read"]
    allowed_tools = models.JSONField("Allowed Tools", default=list)  # ["*"] or specific list
    denied_tools = models.JSONField("Denied Tools", default=list)
    
    # Configuration
    tenant_id = models.CharField("Tenant ID", max_length=255, null=True, blank=True, db_index=True)
    config = models.JSONField("Configuration", default=dict)
    
    # Metadata (updated from Brain data)
    last_activity = models.DateTimeField("Last Activity", null=True, blank=True)
    error_count = models.IntegerField("Error Count", default=0)
    request_count = models.IntegerField("Request Count", default=0)
    
    created_at = models.DateTimeField("Created At", auto_now_add=True)
    updated_at = models.DateTimeField("Updated At", auto_now=True)

    class Meta:
        db_table = "agents"
        verbose_name = "Agent"
        verbose_name_plural = "Agents"
        ordering = ["service", "agent_name"]

    def __str__(self):
        return f"{self.agent_name} ({self.agent_id})"


# ═══════════════════════════════════════════════════════════════════
# NOTE: Execution Data Models Removed
# ═══════════════════════════════════════════════════════════════════
#
# Наступні моделі видалені, оскільки дані тепер читаються з Brain:
#
# - AgentExecution → Brain episodic_events (metadata.event_type = "agent_execution")
# - AgentEvent → Brain episodic_events (metadata.event_type = "agent_event")
# - MemoryEvent → Brain episodic_events (source_type = "episodic")
# - Trace → Brain episodic_events (metadata.trace_type = "trace")
# - ServiceHealth → Redis cache (оновлюється через Celery)
# - MemoryStats → Redis cache (оновлюється через Celery)
#
# Використовуйте BrainDataClient для читання цих даних:
#
#   from src.contextunity.data.brain_client import BrainDataClient
#   
#   client = BrainDataClient(...)
#   executions = await client.get_agent_executions(...)
#   traces = await client.get_traces(...)
#
# ═══════════════════════════════════════════════════════════════════
