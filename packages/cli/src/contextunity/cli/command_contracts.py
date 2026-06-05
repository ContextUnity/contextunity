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
        command="contextunity local up",
        capability="platform:start:local",
        service_owner="cli",
        api_path="local:contextunity.cli.local.supervisor.LocalSupervisor.run_forever",
        tenant_behavior="No explicit tenant; service-level defaults apply.",
        output_modes=("rich",),
        event_behavior="Supervisor/process lifecycle logs only.",
        local_parity=True,
        failure_behavior="Service startup errors are surfaced and command exits non-zero.",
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
