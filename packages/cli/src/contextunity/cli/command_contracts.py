"""Public CLI command contract registry and renderers."""

from __future__ import annotations

from .command_contract_registry_brain import BRAIN_CONSOLIDATION_CONTRACTS
from .command_contract_registry_memory import MEMORY_CONTRACTS
from .command_contract_registry_operations import OPERATIONS_CONTRACTS
from .command_contract_registry_platform import PLATFORM_CONTRACTS
from .command_contract_registry_tooling import TOOLING_CONTRACTS
from .command_contract_types import Capability, CommandContract, OutputMode, ServiceOwner

_COMMAND_CONTRACTS = (
    PLATFORM_CONTRACTS + OPERATIONS_CONTRACTS + BRAIN_CONSOLIDATION_CONTRACTS + MEMORY_CONTRACTS + TOOLING_CONTRACTS
)

__all__ = [
    "CommandContract",
    "Capability",
    "OutputMode",
    "ServiceOwner",
    "command_contracts",
    "find_command_contract",
    "list_command_contracts",
    "render_contracts_markdown",
]


def command_contracts() -> tuple[CommandContract, ...]:
    """Return the immutable command registry in CLI presentation order."""
    return _COMMAND_CONTRACTS


def list_command_contracts() -> tuple[CommandContract, ...]:
    """Return immutable list of known CLI command contracts."""
    return command_contracts()


def find_command_contract(command: str) -> CommandContract | None:
    """Find one command contract by exact command text."""
    return next((contract for contract in _COMMAND_CONTRACTS if contract.command == command), None)


def render_contracts_markdown(contracts: tuple[CommandContract, ...]) -> str:
    """Render command contracts as a markdown table."""
    header = (
        "| Command | Capability | Owner | API Path | Tenant Behavior | Output | Events | Local Parity | "
        "Failure Behavior | Phase |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"
    )
    rows = [
        "| "
        + f"{contract.command} | "
        + f"{' + '.join(contract.capability) if isinstance(contract.capability, tuple) else contract.capability} | "
        + f"{contract.service_owner} | {contract.api_path} | {contract.tenant_behavior} | "
        + f"{', '.join(contract.output_modes)} | {contract.event_behavior} | "
        + f"{'yes' if contract.local_parity else 'no'} | {contract.failure_behavior} | {contract.phase} |"
        for contract in contracts
    ]
    return f"{header}\n" + "\n".join(rows) + "\n"
