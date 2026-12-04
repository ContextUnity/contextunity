"""Public CLI contracts export formats and bounded rendering."""

from __future__ import annotations

import json
from pathlib import Path

from contextunity.core.narrowing import as_json_dict_list
from contextunity.core.types import JsonDict
from typer.testing import CliRunner


def _invoke(arguments: list[str]):
    from contextunity.cli.main import app

    return CliRunner().invoke(app, arguments, terminal_width=1000)


def test_contracts_terminal_projection_is_bounded() -> None:
    result = _invoke(["contracts"])

    assert result.exit_code == 0, result.output
    assert "CLI Command Contracts" in result.output
    assert "contextunity" in result.output
    assert len(result.output) < 100_000


def test_command_contract_public_exports_preserve_registry_order() -> None:
    from contextunity.cli.command_contracts import CommandContract, command_contracts, list_command_contracts

    contracts = command_contracts()

    assert contracts is list_command_contracts()
    assert isinstance(contracts[0], CommandContract)
    assert [contract.command for contract in contracts[:4]] == [
        "contextunity version",
        "contextunity up",
        "contextunity local init",
        "contextunity local up",
    ]
    assert [
        contract.command for contract in contracts if contract.command.startswith("contextunity memory engrams ")
    ] == [
        "contextunity memory engrams propose",
        "contextunity memory engrams curate",
        "contextunity memory engrams list",
        "contextunity memory engrams show",
        "contextunity memory engrams view",
        "contextunity memory engrams focus",
    ]
    assert "contextunity memory cells search" in [contract.command for contract in contracts]


def test_contracts_json_is_structurally_valid_and_bounded() -> None:
    result = _invoke(["contracts", "--json"])

    assert result.exit_code == 0, result.output
    payload = as_json_dict_list(json.loads(result.output))
    assert payload
    assert {"command", "capability", "service_owner", "api_path", "output_modes", "phase"} <= payload[0].keys()
    assert len(result.output) < 100_000


def test_contracts_export_includes_engram_commands() -> None:
    result = _invoke(["contracts", "--json"])

    assert result.exit_code == 0, result.output
    contracts = as_json_dict_list(json.loads(result.output))
    commands: set[str] = set()
    for contract in contracts:
        command = contract["command"]
        assert isinstance(command, str)
        commands.add(command)
    assert {
        "contextunity memory cells search",
        "contextunity memory engrams propose",
        "contextunity memory engrams curate",
        "contextunity memory engrams list",
        "contextunity memory engrams show",
        "contextunity memory engrams view",
        "contextunity memory engrams focus",
    } <= commands


def test_contracts_export_declares_canonical_cell_search() -> None:
    result = _invoke(["contracts", "--json"])

    assert result.exit_code == 0, result.output
    contracts = as_json_dict_list(json.loads(result.output))
    cells = next(contract for contract in contracts if contract.get("command") == "contextunity memory cells search")
    assert cells["capability"] == ["brain:read"]
    assert cells["service_owner"] == "brain"
    assert cells["api_path"] == "sdk:contextunity.core.sdk.BrainClient.search_cells"
    assert cells["output_modes"] == ["rich", "json"]
    tenant_behavior = cells["tenant_behavior"]
    event_behavior = cells["event_behavior"]
    failure_behavior = cells["failure_behavior"]
    assert isinstance(tenant_behavior, str)
    assert isinstance(event_behavior, str)
    assert isinstance(failure_behavior, str)
    assert "bearer-bound tenant" in tenant_behavior
    assert "one terminal summary" in event_behavior
    assert "non-zero without success data" in failure_behavior


def test_contracts_export_declares_exact_engram_permissions_and_sdk_paths() -> None:
    result = _invoke(["contracts", "--json"])

    assert result.exit_code == 0, result.output
    contracts = as_json_dict_list(json.loads(result.output))
    engrams: dict[str, JsonDict] = {}
    for contract in contracts:
        command = contract.get("command")
        if isinstance(command, str) and command.startswith("contextunity memory engrams "):
            engrams[command] = contract

    assert engrams["contextunity memory engrams propose"]["capability"] == [
        "brain:write",
        "admin:write",
    ]
    assert engrams["contextunity memory engrams propose"]["api_path"] == (
        "sdk:contextunity.core.sdk.BrainClient.propose_engram"
    )
    assert engrams["contextunity memory engrams propose"]["output_modes"] == ["rich", "json"]
    propose_failure_behavior = engrams["contextunity memory engrams propose"]["failure_behavior"]
    assert isinstance(propose_failure_behavior, str)
    assert "brain:write/admin:write" in propose_failure_behavior
    assert "without printing proposal Markdown" in propose_failure_behavior
    assert engrams["contextunity memory engrams curate"]["capability"] == [
        "brain:write",
        "admin:write",
    ]
    assert engrams["contextunity memory engrams curate"]["api_path"] == (
        "sdk:contextunity.core.sdk.BrainClient.curate_engram"
    )
    curate_tenant_behavior = engrams["contextunity memory engrams curate"]["tenant_behavior"]
    assert isinstance(curate_tenant_behavior, str)
    assert "brain:write and admin:write" in curate_tenant_behavior
    assert engrams["contextunity memory engrams list"]["capability"] == ["brain:read"]
    assert engrams["contextunity memory engrams list"]["api_path"] == (
        "sdk:contextunity.core.sdk.BrainClient.query_engrams"
    )
    assert engrams["contextunity memory engrams show"]["capability"] == ["brain:read"]
    assert engrams["contextunity memory engrams show"]["api_path"] == (
        "sdk:contextunity.core.sdk.BrainClient.get_engram"
    )

    blackboard = next(
        contract for contract in contracts if contract.get("command") == "contextunity local blackboard-smoke"
    )
    assert blackboard["capability"] == "memory:write"
    assert "local-no-shield posture with CU_TOKEN unset" in str(blackboard["failure_behavior"])

    agent_run = next(contract for contract in contracts if contract.get("command") == "contextunity agent run")
    assert agent_run["capability"] == "router:execute"
    assert "single-tenant token bound to the graph's project" in str(agent_run["tenant_behavior"])
    assert "platform-bound credential" in str(agent_run["failure_behavior"])
    assert "exits 1 before any Router call" in str(agent_run["failure_behavior"])

    status = next(contract for contract in contracts if contract.get("command") == "contextunity status")
    assert status["output_modes"] == ["rich", "json"]
    assert "Exits 1" in str(status["failure_behavior"])


def test_contracts_markdown_output_file_uses_registry_renderer(tmp_path: Path) -> None:
    output_path = tmp_path / "contracts.md"
    result = _invoke(["contracts", "--out", str(output_path)])

    assert result.exit_code == 0, result.output
    rendered = output_path.read_text(encoding="utf-8")
    assert rendered.startswith("| Command | Capability | Owner | API Path |")
    assert "contextunity" in rendered
    assert len(rendered) < 100_000


def test_contracts_json_output_file_is_machine_readable(tmp_path: Path) -> None:
    output_path = tmp_path / "contracts.json"
    result = _invoke(["contracts", "--out", str(output_path), "--format", "json"])

    assert result.exit_code == 0, result.output
    payload = as_json_dict_list(json.loads(output_path.read_text(encoding="utf-8")))
    assert payload
    command = payload[0]["command"]
    assert isinstance(command, str) and command.startswith("contextunity")


def test_contracts_invalid_format_rejects_without_file_write(tmp_path: Path) -> None:
    output_path = tmp_path / "missing" / "contracts.invalid"
    result = _invoke(["contracts", "--out", str(output_path), "--format", "xml"])

    assert result.exit_code == 1
    assert "Invalid --format" in result.output
    assert not output_path.parent.exists()
    assert not output_path.exists()
