"""Public operator contracts for Brain-owned consolidation commands."""

from __future__ import annotations

from .command_contract_types import CommandContract

BRAIN_CONSOLIDATION_CONTRACTS: tuple[CommandContract, ...] = (
    CommandContract(
        command="contextunity brain consolidate trigger",
        capability=("brain:write", "admin:write"),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.start_consolidation",
        tenant_behavior="No CLI tenant selector; Brain derives and verifies tenant, user, and project from the bearer.",
        output_modes=("rich", "json"),
        event_behavior="Starts or exactly replays one Brain-owned durable run; gate-off and no-change create no Worker job or Engram.",
        local_parity=True,
        failure_behavior="Invalid ConsolidationRequest, missing brain:write/admin:write permission, or Brain RPC failure exits non-zero.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity brain consolidate status",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.get_consolidation_run",
        tenant_behavior="No CLI tenant selector; Brain returns only the bearer-owned durable run.",
        output_modes=("rich", "json"),
        event_behavior="Read-only status and next_action; never dispatches, resumes, polls, or curates.",
        local_parity=True,
        failure_behavior="Missing brain:read permission, absent run, or Brain RPC failure exits non-zero.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity brain consolidate explain",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.get_consolidation_run",
        tenant_behavior="No CLI tenant selector; Brain returns only the bearer-owned durable run.",
        output_modes=("rich", "json"),
        event_behavior="Read-only full run explanation and next_action; never dispatches, resumes, polls, or curates.",
        local_parity=True,
        failure_behavior="Missing brain:read permission, absent run, or Brain RPC failure exits non-zero.",
        phase="P5",
    ),
)

__all__ = ("BRAIN_CONSOLIDATION_CONTRACTS",)
