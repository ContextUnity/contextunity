"""Router validation and Brain topology command contracts."""

from __future__ import annotations

from .command_contract_types import CommandContract

TOOLING_CONTRACTS: tuple[CommandContract, ...] = (
    CommandContract(
        command="contextunity router validate",
        capability="router:manifest:validate",
        service_owner="router",
        api_path="local:contextunity.core.manifest.models.ContextUnityProject.model_validate",
        tenant_behavior="No tenant context; validates a local project manifest.",
        output_modes=("rich", "json"),
        event_behavior="Read-only validation; no runtime graph execution.",
        local_parity=True,
        failure_behavior="Invalid YAML/schema exits non-zero; unknown schema never downgrades.",
        phase="P3",
    ),
    CommandContract(
        command="contextunity router model-pool list",
        capability="router:model-policy:read",
        service_owner="router",
        api_path="local:contextunity.router.conductor.catalog.load_model_catalog",
        tenant_behavior="No tenant context; catalog allowlists are operator-owned and path restricted.",
        output_modes=("rich", "json"),
        event_behavior="Read-only model policy inspection.",
        local_parity=True,
        failure_behavior="Missing/invalid/out-of-root catalog exits non-zero.",
        phase="P3",
    ),
    CommandContract(
        command="contextunity memory edges list",
        capability="brain:read",
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.traverse_cell_graph",
        tenant_behavior="Requires an explicit tenant selector; Brain binds traversal to token and scope authority.",
        output_modes=("rich", "json"),
        event_behavior="Read-only topology projection; never returns Cell content.",
        local_parity=True,
        failure_behavior="Invalid scope, budget, or authorization exits non-zero.",
        phase="P5",
    ),
)
