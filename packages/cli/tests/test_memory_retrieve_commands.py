"""CLI adapter proof for canonical redacted retrieval explanations."""

from __future__ import annotations

import json
from pathlib import Path

import grpc
import pytest
from contextunity.cli.client import CLIClient
from contextunity.cli.command_contracts import find_command_contract
from contextunity.cli.commands import retrieve
from contextunity.cli.main import app
from contextunity.core.context_retrieval import (
    RetrieveContextBudget,
    RetrieveContextRequest,
    RetrieveContextResult,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.search_cells import SearchScope
from typer.testing import CliRunner

_RAW_CONTEXT_SENTINEL = "raw-context-item-must-not-render"
_RAW_FACT_SENTINEL = "raw-fact-must-not-render"
_RAW_ENGRAM_REFERENCE = "123e4567-e89b-12d3-a456-426614174000"
_RAW_SOURCE_REFERENCE = "a" * 64
_RAW_PARENT_REFERENCE = "b" * 64


def _result(
    *,
    outcome: str = "context_applied",
    source: str = "graph",
    fallback: str = "none",
    decision: str = "applied",
) -> RetrieveContextResult:
    contains_context = decision == "applied" and outcome == "context_applied"
    return RetrieveContextResult.model_validate(
        {
            "decision": decision,
            "items": (
                [
                    {
                        "kind": "markdown",
                        "engram_id": _RAW_ENGRAM_REFERENCE,
                        "revision": 1,
                        "source_hash": _RAW_SOURCE_REFERENCE,
                        "parent_content_hash": _RAW_PARENT_REFERENCE,
                        "text": _RAW_CONTEXT_SENTINEL,
                    }
                ]
                if contains_context
                else []
            ),
            "facts": [{"key": "operator-note", "value": _RAW_FACT_SENTINEL}] if contains_context else [],
            "explanation": {
                "outcome": outcome,
                "source": source,
                "fallback": fallback,
                "matched_ref_count": 1 if outcome == "context_applied" else 0,
            },
        }
    )


def _assert_no_context_data(output: str) -> None:
    for sentinel in (
        _RAW_CONTEXT_SENTINEL,
        _RAW_FACT_SENTINEL,
        _RAW_ENGRAM_REFERENCE,
        _RAW_SOURCE_REFERENCE,
        _RAW_PARENT_REFERENCE,
        "operator-note",
    ):
        assert sentinel not in output
    assert "items" not in output
    assert "facts" not in output


class RetrieveBrain:
    def __init__(self, result: RetrieveContextResult) -> None:
        self.result = result
        self.requests: list[RetrieveContextRequest] = []
        self.closed = False

    async def retrieve_context(self, request: RetrieveContextRequest) -> RetrieveContextResult:
        self.requests.append(request)
        return self.result

    async def close(self) -> None:
        self.closed = True


class RetrieveRpcError(grpc.RpcError):
    """Typed fake RPC rejection used at the CLI adapter seam."""


class FailingRetrieveBrain:
    def __init__(self) -> None:
        self.events: list[str] = []

    async def retrieve_context(self, _: RetrieveContextRequest) -> RetrieveContextResult:
        self.events.append("retrieve")
        raise RetrieveRpcError("denied")

    async def close(self) -> None:
        self.events.append("close")


def test_retrieve_binds_only_explain_and_exports_its_public_contract() -> None:
    runner = CliRunner()

    help_result = runner.invoke(app, ["memory", "retrieve", "--help"])
    contract = find_command_contract("contextunity memory retrieve --explain")

    assert help_result.exit_code == 0, help_result.output
    assert "--explain" in help_result.output
    assert "--query" in help_result.output
    assert runner.invoke(app, ["memory", "retrieve", "search"]).exit_code != 0
    assert contract is not None
    assert contract.capability == ("brain:read",)
    assert contract.service_owner == "brain"
    assert contract.api_path == "sdk:contextunity.core.sdk.BrainClient.retrieve_context"
    assert contract.output_modes == ("rich", "json")


def test_retrieve_forwards_typed_request_and_renders_only_redacted_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    brain = RetrieveBrain(_result())
    clients: list[CLIClient] = []

    def fake_brain(client: CLIClient) -> RetrieveBrain:
        clients.append(client)
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        [
            "memory",
            "retrieve",
            "--explain",
            "--query",
            "deployment policy",
            "--scope-mode",
            "descendants",
            "--scope-path",
            "project",
            "--scope-max-depth",
            "2",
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
    assert clients[0].tenant is None
    assert clients[0].url == "remote:brain.example:50051"
    assert brain.closed
    assert len(brain.requests) == 1
    request = brain.requests[0]
    assert request.query_text == "deployment policy"
    assert request.scope == SearchScope(mode="descendants", path="project", max_depth=2)
    assert request.budget == RetrieveContextBudget()
    rendered = json.loads(result.output)
    assert result.output == json.dumps(rendered) + "\n"
    assert rendered == brain.result.explanation.model_dump(mode="json")
    _assert_no_context_data(result.output)


def test_retrieve_rich_output_renders_explanation_without_context_data(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    brain = RetrieveBrain(_result())

    def fake_brain(_: CLIClient) -> RetrieveBrain:
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        ["memory", "retrieve", "--explain", "--query", "policy"],
    )

    assert result.exit_code == 0, result.output
    assert "context_applied" in result.output
    _assert_no_context_data(result.output)


@pytest.mark.parametrize(
    ("retrieval_result", "expected_exit"),
    [
        (_result(outcome="context_applied", source="graph", fallback="none"), 0),
        (_result(outcome="degraded", source="graph_then_vector", fallback="vector_once"), 0),
        (_result(outcome="no_evidence", source="graph", fallback="none"), 0),
        (_result(outcome="degraded", source="graph", fallback="none", decision="gate_off"), 1),
    ],
)
def test_retrieve_preserves_graph_fallback_degraded_and_unavailable_explanations(
    monkeypatch: pytest.MonkeyPatch,
    retrieval_result: RetrieveContextResult,
    expected_exit: int,
) -> None:
    runner = CliRunner()
    brain = RetrieveBrain(retrieval_result)

    def fake_brain(_: CLIClient) -> RetrieveBrain:
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        ["memory", "retrieve", "--explain", "--query", "policy", "--json"],
    )

    assert result.exit_code == expected_exit, result.output
    assert brain.closed
    assert json.loads(result.output) == retrieval_result.explanation.model_dump(mode="json")
    _assert_no_context_data(result.output)


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--scope-mode", "exact"],
        ["--query", "x" * 8_193],
    ],
)
def test_retrieve_rejects_invalid_command_or_request_before_client(
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
) -> None:
    runner = CliRunner()
    constructed: list[bool] = []

    def unexpected_client(**_: object) -> None:
        constructed.append(True)
        raise AssertionError("CLIClient must not be constructed for invalid input")

    monkeypatch.setattr(retrieve, "CLIClient", unexpected_client)
    result = runner.invoke(
        app,
        ["memory", "retrieve", "--query", "policy", *arguments],
    )

    assert result.exit_code != 0
    assert not constructed


def test_retrieve_rpc_rejection_closes_client_before_exiting_without_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    brain = FailingRetrieveBrain()

    def fake_brain(_: CLIClient) -> FailingRetrieveBrain:
        return brain

    monkeypatch.setattr(CLIClient, "brain", fake_brain)
    result = runner.invoke(
        app,
        ["memory", "retrieve", "--explain", "--query", "policy", "--json"],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, RetrieveRpcError)
    assert brain.events == ["retrieve", "close"]
    assert result.output == ""


def test_retrieve_credential_rejection_has_no_context_output(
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
            "retrieve",
            "--explain",
            "--query",
            "policy",
            "--profile",
            "missing-profile",
            "--json",
        ],
    )

    assert result.exit_code == 1
    assert isinstance(result.exception, ConfigurationError)
    assert result.output == ""
