"""CLI adapter proof for canonical read-only Cell search."""

from __future__ import annotations

import json
from pathlib import Path

import grpc
import pytest
from contextunity.cli.client import CLIClient
from contextunity.cli.commands import cells
from contextunity.cli.main import app
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.search_cells import (
    SearchCell,
    SearchCellsMetadataFilter,
    SearchCellsResult,
    SearchCellsSummary,
    SearchScope,
)
from typer.testing import CliRunner


def _applied_result(*cells: SearchCell) -> SearchCellsResult:
    scope = SearchScope(mode="tenant")
    return SearchCellsResult(
        cells=cells,
        summary=SearchCellsSummary(decision="applied", effective_scope=scope),
    )


def _gate_off_result() -> SearchCellsResult:
    return SearchCellsResult(cells=(), summary=SearchCellsSummary(decision="gate_off"))


def _cell(cell_id: str = "cell-1") -> SearchCell:
    return SearchCell(
        id=cell_id,
        tenant_id="tenant-a",
        cell_kind="fact",
        content="A canonical Cell.",
        score=0.9,
        source_type="documentation",
    )


class SearchBrain:
    def __init__(self, result: SearchCellsResult) -> None:
        self.result = result
        self.calls: list[dict[str, object]] = []
        self.closed = False

    async def search_cells(self, **kwargs: object) -> SearchCellsResult:
        self.calls.append(kwargs)
        return self.result

    async def close(self) -> None:
        self.closed = True


class SearchRpcError(grpc.RpcError):
    """Typed fake RPC rejection used at the CLI adapter seam."""


class FailingSearchBrain:
    def __init__(self) -> None:
        self.events: list[str] = []

    async def search_cells(self, **_: object) -> SearchCellsResult:
        self.events.append("search")
        raise SearchRpcError("denied")

    async def close(self) -> None:
        self.events.append("close")


def test_cells_group_registers_only_search() -> None:
    runner = CliRunner()

    help_result = runner.invoke(app, ["memory", "cells", "search", "--help"])

    assert help_result.exit_code == 0, help_result.output
    assert "--tenant" in help_result.output
    assert "--query" in help_result.output
    assert runner.invoke(app, ["memory", "cells", "show"]).exit_code != 0


def test_search_forwards_canonical_parameters_renders_ordered_json_and_closes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    brain = SearchBrain(_applied_result(_cell("cell-1"), _cell("cell-2")))
    clients: list[CLIClient] = []

    def fake_brain(client: CLIClient) -> SearchBrain:
        clients.append(client)
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        [
            "memory",
            "cells",
            "search",
            "--tenant",
            "tenant-a",
            "--query",
            "deployment policy",
            "--scope-mode",
            "descendants",
            "--scope-path",
            "project",
            "--scope-max-depth",
            "2",
            "--source-type",
            "documentation",
            "--source-type",
            "documentation",
            "--limit",
            "7",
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
    assert len(brain.calls) == 1
    call = brain.calls[0]
    assert call["tenant_id"] == "tenant-a"
    assert call["query_text"] == "deployment policy"
    scope = call["scope"]
    assert isinstance(scope, SearchScope)
    assert scope.mode == "descendants"
    assert scope.path == "project"
    assert scope.max_depth == 2
    assert call["cell_kinds"] == ()
    assert call["source_types"] == ("documentation", "documentation")
    assert call["metadata_filter"] == SearchCellsMetadataFilter()
    assert call["limit"] == 7
    assert call["retrieval_strategy"] == "semantic"
    assert brain.closed
    rendered = json.loads(result.output)
    assert result.output == json.dumps(rendered) + "\n"
    assert "Search summary:" not in result.output
    assert [item["kind"] for item in rendered] == ["cell", "cell", "summary"]
    assert rendered[0]["cell"]["id"] == "cell-1"
    assert rendered[1]["cell"]["id"] == "cell-2"
    assert rendered[2]["summary"]["decision"] == "applied"
    assert sum(item["kind"] == "summary" for item in rendered) == 1


def test_search_distinguishes_applied_empty_from_gate_off_in_human_and_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    results = iter((_applied_result(), _gate_off_result(), _applied_result(), _gate_off_result()))

    def fake_brain(_: CLIClient) -> SearchBrain:
        return SearchBrain(next(results))

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    arguments = ["memory", "cells", "search", "--tenant", "tenant-a", "--query", "policy"]
    applied_empty = runner.invoke(app, arguments)
    gate_off = runner.invoke(app, arguments)
    applied_empty_json = runner.invoke(app, [*arguments, "--json"])
    gate_off_json = runner.invoke(app, [*arguments, "--json"])

    assert applied_empty.exit_code == 0, applied_empty.output
    assert gate_off.exit_code == 0, gate_off.output
    assert "Search summary: applied (no cells)" in applied_empty.output
    assert "Search summary: gate_off" in gate_off.output
    assert applied_empty.output != gate_off.output
    assert json.loads(applied_empty_json.output) == [
        {
            "kind": "summary",
            "summary": {
                "decision": "applied",
                "effective_scope": {"mode": "tenant", "path": None, "max_depth": None},
                "ranking_mode": "semantic",
                "degraded_reason": None,
            },
        }
    ]
    assert json.loads(gate_off_json.output) == [
        {
            "kind": "summary",
            "summary": {
                "decision": "gate_off",
                "effective_scope": None,
                "ranking_mode": None,
                "degraded_reason": None,
            },
        }
    ]


def _source_type_options(count: int) -> list[str]:
    options: list[str] = []
    for index in range(count):
        options.extend(("--source-type", f"source-{index}"))
    return options


@pytest.mark.parametrize(
    "arguments",
    [
        ["--scope-mode", "exact"],
        ["--source-type", "x" * 129],
        _source_type_options(33),
        ["--limit", "0"],
        ["--limit", "101"],
    ],
)
def test_search_rejects_invalid_request_before_client_or_rpc(
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
) -> None:
    runner = CliRunner()
    constructed: list[bool] = []

    def unexpected_client(**_: object) -> None:
        constructed.append(True)
        raise AssertionError("CLIClient must not be constructed for invalid input")

    monkeypatch.setattr(cells, "CLIClient", unexpected_client)
    result = runner.invoke(
        app,
        ["memory", "cells", "search", "--tenant", "tenant-a", "--query", "policy", *arguments],
    )

    assert result.exit_code != 0
    assert not constructed


def test_search_rpc_rejection_closes_client_before_exiting_without_success_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    brain = FailingSearchBrain()

    def fake_brain(_: CLIClient) -> FailingSearchBrain:
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        ["memory", "cells", "search", "--tenant", "tenant-a", "--query", "policy", "--json"],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, SearchRpcError)
    assert brain.events == ["search", "close"]
    assert result.output == ""


def test_search_credential_rejection_has_no_success_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", str(tmp_path / "missing-credentials.json"))

    result = runner.invoke(
        app,
        [
            "memory",
            "cells",
            "search",
            "--tenant",
            "tenant-a",
            "--query",
            "policy",
            "--profile",
            "missing-profile",
            "--json",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, ConfigurationError)
    assert "cell-1" not in result.output
    assert "Search summary" not in result.output
    assert '"summary"' not in result.output
