"""CLI exposes only read-only canonical CellEdge traversal."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.cli.client import CLIClient
from contextunity.cli.main import app
from contextunity.core.cell_edges import TraverseCellGraphInput
from contextunity.core.exceptions import ConfigurationError
from typer.testing import CliRunner


class TraversalBrain:
    def __init__(self) -> None:
        self.requests: list[TraverseCellGraphInput] = []
        self.closed = False

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> object:
        self.requests.append(request)
        return {"nodes": [], "edges": []}

    async def close(self) -> None:
        self.closed = True


def test_list_command_constructs_client_and_traverses_topology_scope(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    entrypoint_id = str(uuid4())
    clients: list[CLIClient] = []
    brain = TraversalBrain()

    def fake_brain(client: CLIClient) -> TraversalBrain:
        clients.append(client)
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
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
            "--profile",
            "remote",
            "--url",
            "remote:brain.example:50051",
            "--token-file",
            "-",
            "--json",
        ],
        input="operator-token",
    )

    assert result.exit_code == 0, result.output
    assert len(clients) == 1
    assert clients[0].profile == "remote"
    assert clients[0].tenant == "tenant-a"
    assert clients[0].url == "remote:brain.example:50051"
    assert len(brain.requests) == 1
    request = brain.requests[0]
    assert request.tenant_id == "tenant-a"
    assert request.entrypoint_ids == (UUID(entrypoint_id),)
    assert request.scope.mode == "descendants"
    assert request.scope.path == "project"
    assert request.scope.max_depth == 2
    assert request.relations[0].value == "SUPPORTS"
    assert request.max_hops == 3
    assert request.limit == 37
    assert brain.closed


def test_list_command_refuses_missing_operator_credentials_before_topology_traversal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    entrypoint_id = str(uuid4())
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "missing-credentials.json"))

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
            "--profile",
            "missing-profile",
            "--json",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, ConfigurationError)
    assert "Unknown operator profile 'missing-profile'" in str(result.exception)
    assert entrypoint_id not in result.output
    assert '"nodes"' not in result.output
    assert '"edges"' not in result.output


def test_cell_edges_group_is_read_only_and_registered_only_under_memory() -> None:
    runner = CliRunner()
    list_help = runner.invoke(app, ["memory", "edges", "list", "--help"])

    assert list_help.exit_code == 0, list_help.output
    assert runner.invoke(app, ["memory", "edges", "create"]).exit_code != 0
    assert runner.invoke(app, ["memory", "edges", "revise"]).exit_code != 0
    assert runner.invoke(app, ["cell-edges", "--help"]).exit_code != 0
