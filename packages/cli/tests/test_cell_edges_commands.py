"""CLI exposes only read-only canonical CellEdge traversal."""

from __future__ import annotations

from uuid import UUID, uuid4

from contextunity.cli.command_contracts import find_command_contract
from contextunity.cli.commands import cell_edges
from contextunity.cli.main import app
from contextunity.core.cell_edges import TraverseCellGraphInput
from typer.testing import CliRunner


def test_list_command_forwards_topology_scope(monkeypatch) -> None:
    runner = CliRunner()
    entrypoint_id = str(uuid4())
    received: list[object] = []

    async def fake_list(**kwargs: object) -> object:
        received.append(kwargs["request"])
        return {"nodes": [], "edges": []}

    monkeypatch.setattr(cell_edges, "_list", fake_list)
    result = runner.invoke(
        app,
        [
            "memory",
            "edges",
            "list",
            "--tenant",
            "tenant-a",
            "--entrypoint",
            entrypoint_id,
            "--scope-mode",
            "descendants",
            "--scope-path",
            "project",
            "--scope-max-depth",
            "2",
            "--relation",
            "SUPPORTS",
            "--max-hops",
            "3",
            "--limit",
            "37",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.output
    assert len(received) == 1
    assert isinstance(received[0], TraverseCellGraphInput)
    assert received[0].tenant_id == "tenant-a"
    assert received[0].entrypoint_ids == (UUID(entrypoint_id),)
    assert received[0].scope.mode == "descendants"
    assert received[0].scope.path == "project"
    assert received[0].scope.max_depth == 2
    assert received[0].relations[0].value == "SUPPORTS"
    assert received[0].max_hops == 3
    assert received[0].limit == 37


def test_cell_edges_group_is_read_only_and_registered_only_under_memory() -> None:
    runner = CliRunner()
    list_help = runner.invoke(app, ["memory", "edges", "list", "--help"])

    assert list_help.exit_code == 0, list_help.output
    assert runner.invoke(app, ["memory", "edges", "create"]).exit_code != 0
    assert runner.invoke(app, ["memory", "edges", "revise"]).exit_code != 0
    assert runner.invoke(app, ["cell-edges", "--help"]).exit_code != 0


def test_command_registry_exposes_only_read_only_cell_edge_contract() -> None:
    assert find_command_contract("contextunity memory edges list") is not None
    assert find_command_contract("contextunity memory edges create") is None
    assert find_command_contract("contextunity memory edges revise") is None
