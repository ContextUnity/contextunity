"""Reusable CLI command contract schema and registry."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

Capability = str
ServiceOwner = Literal["cli", "brain", "router", "worker", "shield", "forge", "core"]
OutputMode = Literal["rich", "json", "jsonl", "quiet"]


class CommandContract(BaseModel):
    """Typed contract for one CLI command behavior."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    command: str = Field(min_length=1)
    capability: Capability = Field(min_length=1)
    service_owner: ServiceOwner
    api_path: str = Field(min_length=1)
    tenant_behavior: str = Field(min_length=1)
    output_modes: tuple[OutputMode, ...] = Field(min_length=1)
    event_behavior: str = Field(min_length=1)
    local_parity: bool
    failure_behavior: str = Field(min_length=1)
    phase: str = Field(min_length=2)


_COMMAND_CONTRACTS: tuple[CommandContract, ...] = (
    CommandContract(
        command="contextunity version",
        capability="public:read",
        service_owner="cli",
        api_path="local:contextunity.cli.__version__",
        tenant_behavior="No tenant context required.",
        output_modes=("rich",),
        event_behavior="No event emission.",
        local_parity=True,
        failure_behavior="Print local error and exit non-zero if import fails.",
        phase="P0",
    ),
    CommandContract(
        command="contextunity up",
        capability="platform:start",
        service_owner="cli",
        api_path="local:contextunity.cli.local.supervisor.LocalSupervisor.run_forever",
        tenant_behavior="Uses configured default target; no explicit tenant.",
        output_modes=("rich",),
        event_behavior="Supervisor/process lifecycle logs only.",
        local_parity=True,
        failure_behavior="Unknown target or config load failure exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local init",
        capability="platform:bootstrap:local",
        service_owner="cli",
        api_path="local:config init + local auth login",
        tenant_behavior="Seeds local config; optional tenant-scoped login via follow-up command.",
        output_modes=("rich",),
        event_behavior="Writes config dir, .env, and credentials.json (0600).",
        local_parity=True,
        failure_behavior="Config or auth failure exits non-zero; --skip-auth bypasses login only.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local up",
        capability="platform:start:local",
        service_owner="cli",
        api_path="local:contextunity.cli.local.supervisor.LocalSupervisor.run_forever",
        tenant_behavior="No explicit tenant; service-level defaults apply.",
        output_modes=("rich",),
        event_behavior="Supervisor/process lifecycle logs only.",
        local_parity=True,
        failure_behavior="Missing local operator credentials exits non-zero with login hint.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local blackboard-smoke",
        capability="memory:write",
        service_owner="brain",
        api_path="sdk:contextunity.core.sdk.BrainClient.write_blackboard/read_blackboard",
        tenant_behavior=(
            "Attenuates the resolved operator token to memory:read/memory:write scoped to "
            "--tenant before calling Brain — least privilege, and required since "
            "ReadBlackboard resolves its tenant from token.allowed_tenants only."
        ),
        output_modes=("rich",),
        event_behavior="tool_result-style success/failure printed to console; no event bus emission yet.",
        local_parity=True,
        failure_behavior="Non-zero exit with the underlying PlatformServiceError on any RPC failure.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity status",
        capability="platform:status:read",
        service_owner="core",
        api_path="sdk:contextunity.core.discovery.discover_services",
        tenant_behavior="No tenant override; reads control-plane service registrations.",
        output_modes=("rich",),
        event_behavior="Read-only status query, no event emission.",
        local_parity=True,
        failure_behavior="Partial status shown when integrations are unreachable.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity config init",
        capability="config:write",
        service_owner="cli",
        api_path="local:file-system writes under config dir and CWD .env",
        tenant_behavior="No tenant context; writes operator config.",
        output_modes=("rich",),
        event_behavior="No event emission.",
        local_parity=True,
        failure_behavior="Prompted overwrite or explicit non-zero on write failure.",
        phase="P0",
    ),
    CommandContract(
        command="contextunity config show",
        capability="config:read",
        service_owner="cli",
        api_path="sdk:contextunity.cli.config.get_cli_config",
        tenant_behavior="No tenant override; reports resolved operator config.",
        output_modes=("rich", "json"),
        event_behavior="Read-only inspection, no event emission.",
        local_parity=True,
        failure_behavior="Errors surface with readable diagnostics; exits non-zero on fatal config errors.",
        phase="P0",
    ),
    CommandContract(
        command="contextunity local auth login",
        capability="admin:all",
        service_owner="cli",
        api_path="local:contextunity.core.operator_auth.mint_local_operator_token",
        tenant_behavior="Default platform admin:all (24h TTL, kind=local-platform-admin); --tenant → admin:read scoped.",
        output_modes=("rich",),
        event_behavior="Writes CU_CONFIG_DIR/credentials.json (0600) with target=local audience.",
        local_parity=True,
        failure_behavior="Fails closed without CU_PLATFORM_SECRET; exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity auth login",
        capability="admin:read",
        service_owner="shield",
        api_path="grpc:ShieldService/IssueSessionToken",
        tenant_behavior="Project-scoped Shield session; allowed_tenants bound to project policy.",
        output_modes=("rich",),
        event_behavior="Writes ~/.contextunity/credentials.json (0600).",
        local_parity=False,
        failure_behavior="Shield unreachable or denied → non-zero exit with RPC detail.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity auth status",
        capability="admin:read",
        service_owner="cli",
        api_path="local:contextunity.cli.auth.load_profile",
        tenant_behavior="Reads stored profile metadata only.",
        output_modes=("rich", "json"),
        event_behavior="No event emission.",
        local_parity=True,
        failure_behavior="Missing profile exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity forge traces",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/AdminSearchTraces",
        tenant_behavior="Tenant from --tenant; token must grant tenant or admin:all.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity forge status",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/ListTenants+AdminGetAnalyticsSummary",
        tenant_behavior="Optional --tenant filter for analytics.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity-forge status",
        capability="admin:read",
        service_owner="forge",
        api_path="grpc:BrainService/ListTenants+AdminGetAnalyticsSummary",
        tenant_behavior="Operator bearer (CLI credentials); same Brain admin contract.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing operator bearer or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity-forge traces",
        capability="admin:read",
        service_owner="forge",
        api_path="grpc:BrainService/AdminSearchTraces",
        tenant_behavior="--tenant required unless admin:all on Forge token.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing operator bearer or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity forge memory",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/AdminGetMemoryLayerStats",
        tenant_behavior="Optional --tenant filter for per-layer stats.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity forge conversations",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/QueryConversationHistory",
        tenant_behavior="Required exact --tenant and --user bounded recent projection.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local auth profiles",
        capability="public:read",
        service_owner="cli",
        api_path="local:contextunity.core.operator_credentials.list_profiles",
        tenant_behavior="No tenant context — lists stored profile names only.",
        output_modes=("rich", "json"),
        event_behavior="No event emission.",
        local_parity=True,
        failure_behavior="No profiles stored exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local auth status",
        capability="public:read",
        service_owner="cli",
        api_path="local:contextunity.core.operator_credentials.load_profile",
        tenant_behavior="Reads stored local profile metadata only; prints allowed_tenants if scoped.",
        output_modes=("rich", "json"),
        event_behavior="Prints the local-HMAC-seam disclaimer explicitly; no event emission.",
        local_parity=True,
        failure_behavior="Missing profile exits non-zero with a login hint.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity local auth logout",
        capability="admin:all",
        service_owner="cli",
        api_path="local:contextunity.core.operator_credentials.clear_profile",
        tenant_behavior="No tenant context — removes the named local profile only.",
        output_modes=("rich",),
        event_behavior="Deletes the profile entry from credentials.json.",
        local_parity=True,
        failure_behavior="No credentials for profile exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity auth logout",
        capability="admin:read",
        service_owner="cli",
        api_path="local:contextunity.cli.auth.clear_profile",
        tenant_behavior="No tenant context — removes the named remote profile only.",
        output_modes=("rich",),
        event_behavior="Deletes the profile entry from credentials.json.",
        local_parity=False,
        failure_behavior="No credentials for profile exits non-zero.",
        phase="P1",
    ),
    CommandContract(
        command="contextunity tenant list",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/ListTenants",
        tenant_behavior="No tenant filter — lists tenants the token may administer.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity tenant stats",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/AdminGetAnalyticsSummary+AdminGetMemoryLayerStats",
        tenant_behavior="--tenant required; token must grant that tenant or admin:all.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity agent run",
        capability="agent:execute",
        service_owner="router",
        api_path="grpc:RouterService/ExecuteAgent",
        tenant_behavior="Tenant derived from the resolved token — never passed in-band; a mismatch is rejected server-side.",
        output_modes=("rich", "json"),
        event_behavior="Executes the named graph; Router emits its own trace/provenance events.",
        local_parity=True,
        failure_behavior="Unknown graph, Shield block, or RPC error exits non-zero.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity agent traces",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/AdminSearchTraces",
        tenant_behavior="Optional --tenant/--agent-id filters; token must grant tenant or admin:all.",
        output_modes=("rich", "json"),
        event_behavior="Read-only admin query.",
        local_parity=True,
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
        phase="P2",
    ),
    CommandContract(
        command="contextunity agent trace",
        capability="admin:read",
        service_owner="brain",
        api_path="grpc:BrainService/AdminGetTraceDetails",
        tenant_behavior="Optional --tenant constrains the detail lookup; Brain requires it unless the token has admin:all and verifies stored ownership.",
        output_modes=("rich", "json"),
        event_behavior="Read-only terminal Trace detail; no storage, Redis, or exporter fallback.",
        local_parity=True,
        failure_behavior="Malformed/foreign/missing trace, missing token, or Brain RPC error exits non-zero.",
        phase="P4",
    ),
    CommandContract(
        command="contextunity debug cases",
        capability="trace:read",
        service_owner="brain",
        api_path="grpc:BrainService/QueryDebugCases+QueryRecurringFaults",
        tenant_behavior="Required --tenant selects the client profile; Brain derives and verifies tenant from the token.",
        output_modes=("rich", "json"),
        event_behavior="Read-only bounded UDB query; no storage, Redis, or exporter fallback.",
        local_parity=True,
        failure_behavior="Missing token, invalid bounds, foreign tenant, disabled UDB, or Brain RPC error exits non-zero.",
        phase="P4",
    ),
    CommandContract(
        command="contextunity debug case",
        capability="trace:read",
        service_owner="brain",
        api_path="grpc:BrainService/GetDebugCase",
        tenant_behavior="Required --tenant selects the client profile; Brain returns only token-owned case history.",
        output_modes=("rich", "json"),
        event_behavior="Read-only bounded case detail; no storage, Redis, or exporter fallback.",
        local_parity=True,
        failure_behavior="Malformed/foreign case, invalid history limit, disabled UDB, or Brain RPC error exits non-zero.",
        phase="P4",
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
        failure_behavior="Missing token or Brain RPC error exits non-zero.",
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
        failure_behavior="Validation error or Brain RPC error exits non-zero.",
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
        command="contextunity docs refresh",
        capability="admin:write",
        service_owner="forge",
        api_path="local:contextunity.forge.documentation.jobs.enqueue_doc_refresh_job",
        tenant_behavior="No tenant argument; Forge worker uses the fixed _doc service credential.",
        output_modes=("json",),
        event_behavior="Appends one bounded durable Forge refresh request.",
        local_parity=True,
        failure_behavior="Invalid scope exits 2; unavailable local Forge exits 1.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity docs delete",
        capability="admin:write",
        service_owner="forge",
        api_path="local:contextunity.forge.documentation.jobs.enqueue_doc_delete_job",
        tenant_behavior="No tenant argument; Forge worker uses the fixed _doc service credential.",
        output_modes=("json",),
        event_behavior="Appends one bounded durable Forge deletion request.",
        local_parity=True,
        failure_behavior="Invalid or empty source set exits 2; unavailable local Forge exits 1.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity docs rename",
        capability="admin:write",
        service_owner="forge",
        api_path="local:contextunity.forge.documentation.jobs.enqueue_doc_rename_job",
        tenant_behavior="No tenant argument; Forge worker uses the fixed _doc service credential.",
        output_modes=("json",),
        event_behavior="Appends ordered delete and target-publication work.",
        local_parity=True,
        failure_behavior="Invalid source or replacement exits 2; unavailable local Forge exits 1.",
        phase="P5",
    ),
    CommandContract(
        command="contextunity docs status",
        capability="admin:read",
        service_owner="forge",
        api_path="local:contextunity.forge.documentation.jobs.get_doc_job_status",
        tenant_behavior="No tenant argument; status is workspace-scoped by the local Forge repository.",
        output_modes=("json",),
        event_behavior="Reads bounded durable job metadata without source content.",
        local_parity=True,
        failure_behavior="Malformed job ID exits 2, unknown job exits 3, unavailable Forge exits 1.",
        phase="P5",
    ),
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


def list_command_contracts() -> tuple[CommandContract, ...]:
    """Return immutable list of known CLI command contracts."""
    return _COMMAND_CONTRACTS


def find_command_contract(command: str) -> CommandContract | None:
    """Find one command contract by exact command text."""
    for contract in _COMMAND_CONTRACTS:
        if contract.command == command:
            return contract
    return None


def render_contracts_markdown(contracts: tuple[CommandContract, ...]) -> str:
    """Render command contracts as a markdown table."""
    header = (
        "| Command | Capability | Owner | API Path | Tenant Behavior | Output | Events | Local Parity | "
        "Failure Behavior | Phase |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    )
    rows: list[str] = []
    for contract in contracts:
        rows.append(
            "| "
            + f"{contract.command} | "
            + f"{contract.capability} | "
            + f"{contract.service_owner} | "
            + f"{contract.api_path} | "
            + f"{contract.tenant_behavior} | "
            + f"{', '.join(contract.output_modes)} | "
            + f"{contract.event_behavior} | "
            + f"{'yes' if contract.local_parity else 'no'} | "
            + f"{contract.failure_behavior} | "
            + f"{contract.phase} |"
        )
    return f"{header}\n" + "\n".join(rows) + "\n"
