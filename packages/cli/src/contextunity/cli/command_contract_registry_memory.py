"""Brain memory, synapse, and Engram command contracts."""

from __future__ import annotations

from .command_contract_types import CommandContract

MEMORY_CONTRACTS: tuple[CommandContract, ...] = (
    CommandContract(
        command="contextunity memory cells search",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.search_cells",
        tenant_behavior=(
            "The required --tenant selector and canonical SearchScope are forwarded; Brain verifies the selector "
            "against the bearer-bound tenant before use-case I/O."
        ),
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission; rich and JSON render canonical Cells in order followed by one terminal summary.",
        local_parity=True,
        failure_behavior="Invalid input, missing brain:read permission, or Brain RPC rejection exits non-zero without success data.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory retrieve --explain",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.retrieve_context",
        tenant_behavior="No --tenant selector; Brain derives tenancy and authorization from the bearer-bound token.",
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission; renders only the canonical redacted retrieval explanation.",
        local_parity=True,
        failure_behavior="Invalid request, unavailable retrieval, missing brain:read permission, or Brain RPC rejection exits non-zero without context data.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory synapses query",
        capability="memory:read",
        service_owner="brain",
        api_path="grpc:BrainService/QuerySynapses",
        tenant_behavior="Tenant derived from the resolved token; --tenant override rejected server-side on mismatch.",
        output_modes=("rich", "json"),
        event_behavior="Read-only query, no event emission.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero; a disabled synapses gate exits 1 with the config key to set.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity memory synapses record",
        capability="memory:write",
        service_owner="brain",
        api_path="grpc:BrainService/RecordSynapse",
        tenant_behavior="Tenant derived from the resolved token; --tenant override rejected server-side on mismatch.",
        output_modes=("rich", "json"),
        event_behavior="Writes one BrainSynapse row; oversized --action-data is PassByRef-converted server-side.",
        local_parity=True,
        failure_behavior="Validation error or Brain RPC error exits non-zero; a disabled synapses gate exits 1 with the config key to set.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity memory synapses update-q",
        capability="memory:write",
        service_owner="brain",
        api_path="grpc:BrainService/UpdateSynapseQ",
        tenant_behavior="No --tenant flag; ownership resolved server-side from the token's allowed_tenants.",
        output_modes=("rich", "json"),
        event_behavior="Updates Q-values/fault/status on one Synapse; requires --review-id or --event-id provenance.",
        local_parity=True,
        failure_behavior="Missing provenance key or Brain RPC error exits non-zero.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity memory engrams propose",
        capability=("brain:write", "admin:write"),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.propose_engram",
        tenant_behavior="No CLI tenant selector; Brain authorizes the configured operator token, which requires both brain:write and admin:write.",
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission; renders only draft metadata, never proposal Markdown.",
        local_parity=True,
        failure_behavior="Invalid local proposal envelope, missing brain:write/admin:write permission, or Brain RPC failure exits non-zero without printing proposal Markdown.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory engrams curate",
        capability=("brain:write", "admin:write"),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.curate_engram",
        tenant_behavior="No CLI tenant selector; Brain authorizes the configured operator token, which requires both brain:write and admin:write.",
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission.",
        local_parity=True,
        failure_behavior="Invalid local envelope, missing brain:write/admin:write permission, or Brain RPC failure exits non-zero without printing input content.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory engrams list",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.query_engrams",
        tenant_behavior=(
            "No CLI tenant selector; caller supplies --scope-mode/--scope-path and Brain verifies "
            "the bearer-bound tenant, user, project, and effective SearchScope."
        ),
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission.",
        local_parity=True,
        failure_behavior="Invalid limit or Brain RPC failure exits non-zero.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory engrams show",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.get_engram",
        tenant_behavior="No CLI tenant selector; Brain authorizes the configured brain:read operator token.",
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission.",
        local_parity=True,
        failure_behavior="Unavailable or absent Engram exits non-zero without an empty success response.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory engrams view",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.get_engram_view",
        tenant_behavior=(
            "No CLI tenant selector; Brain derives tenant and authorization from the bearer, while CLI pins the "
            "View request to the returned authorized Engram parent."
        ),
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission; unavailable or stale View reauthorizes and renders Brain Markdown fallback.",
        local_parity=True,
        failure_behavior="Denied or absent Engram exits non-zero; only an authorized unavailable View falls back to Markdown.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity memory engrams focus",
        capability=("brain:read",),
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.focus_engram_view",
        tenant_behavior=(
            "No CLI tenant selector; Brain derives tenant and authorization from the bearer, while CLI pins focus "
            "to the returned authorized Engram parent."
        ),
        output_modes=("rich", "json"),
        event_behavior="No CLI event emission; unavailable or stale View reauthorizes and renders Brain Markdown fallback.",
        local_parity=True,
        failure_behavior="Denied, absent, or rejected focus exits non-zero; only an authorized unavailable View falls back to Markdown.",
        phase="P5",
    ),
)
