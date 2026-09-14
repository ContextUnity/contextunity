"""CLI forwarding and read-only behavior for Brain consolidation runs."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

import pytest
from contextunity.core.consolidation import ConsolidationRequest, ConsolidationRun, ConsolidationRunExplanation
from contextunity.core.search_cells import SearchScope
from typer.testing import CliRunner


def _request() -> ConsolidationRequest:
    return ConsolidationRequest(operation_id=uuid4(), scope=SearchScope(mode="tenant"))


def _run(request: ConsolidationRequest) -> ConsolidationRun:
    return ConsolidationRun(
        run_id=uuid4(),
        operation_id=request.operation_id,
        request_digest=request.canonical_digest(),
        status="planned",
        scope=request.scope,
    )


@dataclass
class FakeBrain:
    run: ConsolidationRun
    requests: list[ConsolidationRequest] = field(default_factory=list)
    reads: list[UUID] = field(default_factory=list)
    next_action: Literal["none", "resume_start"] = "none"
    missing: bool = False
    closed: int = 0

    async def start_consolidation(self, request: ConsolidationRequest) -> ConsolidationRun:
        self.requests.append(request)
        return self.run

    async def get_consolidation_run(self, run_id: UUID) -> ConsolidationRunExplanation | None:
        self.reads.append(run_id)
        if self.missing:
            return None
        return ConsolidationRunExplanation(run=self.run, next_action=self.next_action)

    async def close(self) -> None:
        self.closed += 1


@dataclass(frozen=True)
class FakeCLIClient:
    brain_client: FakeBrain

    def brain(self) -> FakeBrain:
        return self.brain_client


def _invoke(arguments: list[str]):
    from contextunity.cli.main import app

    return CliRunner().invoke(app, arguments, terminal_width=1000)


def _install_client(
    monkeypatch: pytest.MonkeyPatch, brain: FakeBrain
) -> list[tuple[str | None, str | None, str | None]]:
    from contextunity.cli import client as cli_client

    calls: list[tuple[str | None, str | None, str | None]] = []

    def create_client(*, profile: str | None, tenant: str | None, url: str | None, token: str | None) -> FakeCLIClient:
        assert tenant is None
        calls.append((profile, url, token))
        return FakeCLIClient(brain)

    monkeypatch.setattr(cli_client, "create_cli_client", create_client)
    return calls


def test_trigger_validates_and_forwards_the_typed_request(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    request = _request()
    brain = FakeBrain(_run(request))
    client_calls = _install_client(monkeypatch, brain)
    input_path = tmp_path / "consolidation.json"
    input_path.write_text(request.model_dump_json(), encoding="utf-8")

    result = _invoke(
        [
            "brain",
            "consolidate",
            "trigger",
            "--input",
            str(input_path),
            "--profile",
            "operator",
            "--url",
            "brain.example:50051",
            "--token",
            "operator-bearer",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert brain.requests == [request]
    assert brain.closed == 1
    assert client_calls == [("operator", "brain.example:50051", "operator-bearer")]
    assert json.loads(result.output) == brain.run.model_dump(mode="json")


def test_trigger_rejects_invalid_request_before_constructing_a_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    input_path = tmp_path / "invalid-consolidation.json"
    input_path.write_text('{"scope": {"mode": "tenant"}}', encoding="utf-8")
    calls: list[object] = []

    def unexpected_client(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("Brain client must not be constructed")

    from contextunity.cli import client as cli_client

    monkeypatch.setattr(cli_client, "create_cli_client", unexpected_client)

    result = _invoke(["brain", "consolidate", "trigger", "--input", str(input_path)])

    assert result.exit_code != 0
    assert "valid ConsolidationRequest" in result.output
    assert calls == []


@pytest.mark.parametrize("command", ["status", "explain"])
def test_read_commands_surface_resume_without_dispatching(monkeypatch: pytest.MonkeyPatch, command: str) -> None:
    request = _request()
    brain = FakeBrain(_run(request), next_action="resume_start")
    client_calls = _install_client(monkeypatch, brain)

    result = _invoke(
        ["brain", "consolidate", command, "--run-id", str(brain.run.run_id), "--token", "operator-bearer", "--json"]
    )

    assert result.exit_code == 0, result.output
    assert brain.requests == []
    assert brain.reads == [brain.run.run_id]
    assert brain.closed == 1
    assert client_calls == [("default", None, "operator-bearer")]
    assert json.loads(result.output) == {"run": brain.run.model_dump(mode="json"), "next_action": "resume_start"}


def test_read_missing_run_is_nonzero_and_closes_client(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request()
    brain = FakeBrain(_run(request), missing=True)
    _install_client(monkeypatch, brain)

    result = _invoke(["brain", "consolidate", "status", "--run-id", str(brain.run.run_id)])

    assert result.exit_code != 0
    assert "Consolidation run unavailable or not found." in result.output
    assert brain.requests == []
    assert brain.reads == [brain.run.run_id]
    assert brain.closed == 1


def test_consolidation_help_declares_the_only_entry_point_and_gate_behavior() -> None:
    result = _invoke(["brain", "consolidate", "--help"])

    assert result.exit_code == 0, result.output
    assert "trigger" in result.output
    assert "status" in result.output
    assert "explain" in result.output
    assert "Brain Dreamer" in result.output
    assert "Worker" in result.output
    assert "gates default off" in result.output
    assert "Brain Dreamer owns planning and curation" in result.output
    assert "no-change" in result.output
    assert "memory writes" in result.output


def test_consolidation_contract_registry_names_the_real_sdk_and_read_only_semantics() -> None:
    from contextunity.cli.command_contracts import find_command_contract

    trigger = find_command_contract("contextunity brain consolidate trigger")
    status = find_command_contract("contextunity brain consolidate status")
    explain = find_command_contract("contextunity brain consolidate explain")

    assert trigger is not None
    assert trigger.capability == ("brain:write", "admin:write")
    assert trigger.api_path == "sdk:contextunity.core.sdk.BrainClient.start_consolidation"
    assert status is not None
    assert explain is not None
    assert status.api_path == explain.api_path == "sdk:contextunity.core.sdk.BrainClient.get_consolidation_run"
    assert "never dispatches" in status.event_behavior
    assert "never dispatches" in explain.event_behavior
