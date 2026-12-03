"""CLI projections for authenticated Brain Engram operations."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from hashlib import sha256
from pathlib import Path
from typing import IO
from uuid import uuid4

import pytest
from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engram_view import (
    EngramViewFocusResponse,
    EngramViewIndex,
    EngramViewLine,
    EngramViewPromptCacheMetadata,
    EngramViewRequest,
    FocusEngramViewRequest,
)
from contextunity.core.engrams import (
    EngramCommand,
    EngramDependencyReceipt,
    EngramEligibilityDecision,
    EngramGovernanceState,
    EngramMaterializationState,
    EngramProvenanceReceipt,
    EngramQuery,
    EngramRecord,
    ProposeEngramInput,
)
from contextunity.core.search_cells import SearchScope
from typer.testing import CliRunner


def _command() -> EngramCommand:
    return EngramCommand.model_validate_json(
        json.dumps(
            {
                "operation_id": str(uuid4()),
                "markdown": "# Curated runbook\n\nUse the approved route.",
                "kind": "runbook",
                "linked_cell_ids": [str(uuid4())],
                "evidence_refs": [{"kind": "brain_cell", "id": str(uuid4())}],
                "submitted_confidence": 0.8,
            }
        ),
        strict=True,
    )


def _proposal() -> ProposeEngramInput:
    command = _command()
    return ProposeEngramInput(
        operation_id=command.operation_id,
        markdown=command.markdown,
        kind=command.kind,
        linked_cell_ids=command.linked_cell_ids,
        evidence_refs=command.evidence_refs,
        submitted_confidence=command.submitted_confidence,
    )


def _record() -> EngramRecord:
    reference = _command()
    linked_cell_id = uuid4()
    evidence_id = uuid4()
    content_hash = sha256(reference.markdown.encode()).hexdigest()
    source_hash = "b" * 64
    scope = SearchScope(mode="exact", path="system")
    dependency = EngramDependencyReceipt(
        cell_id=linked_cell_id,
        content_hash="sha256:" + content_hash,
        source_id=evidence_id,
        source_revision_id=uuid4(),
        manifest_hash="sha256:" + source_hash,
        scope_path="system",
        visibility="tenant",
        owner_user_id="test-user",
    )
    provenance = EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash=source_hash,
        dependency_ids=(str(linked_cell_id),),
        dependencies=(dependency,),
        scope=scope,
        visibility="tenant",
    )
    return EngramRecord(
        engram_id=uuid4(),
        revision=1,
        kind=reference.kind,
        markdown=reference.markdown,
        content_hash=content_hash,
        source_hash=source_hash,
        materialization_state=EngramMaterializationState("active"),
        governance_state=EngramGovernanceState("provisional"),
        eligibility=EngramEligibilityDecision(eligible=True, reason="approved", policy_version="test-policy"),
        submitted_confidence=reference.submitted_confidence,
        effective_confidence=0.5,
        cap_policy_version="test-cap-policy",
        scope_path="system",
        visibility="tenant",
        cache_key=engram_cache_key(
            content_hash=content_hash,
            source_hash=source_hash,
            scope=scope,
            visibility="tenant",
            source_visibility="tenant",
            redaction_status="not_redacted",
            source_type="manual",
            reviewer_state="not_required",
        ),
        cache_scope=scope,
        linked_cell_ids=(linked_cell_id,),
        evidence_refs=reference.evidence_refs,
        provenance=provenance,
    )


def _proposal_record() -> EngramRecord:
    return _record().model_copy(
        update={
            "materialization_state": EngramMaterializationState.DRAFT,
            "governance_state": EngramGovernanceState.REVIEW_REQUIRED,
            "eligibility": EngramEligibilityDecision(
                eligible=False,
                reason="review_required",
                policy_version="test-policy",
            ),
        }
    )


def _view(record: EngramRecord) -> EngramViewIndex:
    return EngramViewIndex(
        engram_id=record.engram_id,
        revision=record.revision,
        source_hash=record.source_hash,
        parent_content_hash=record.content_hash,
        content_hash="c" * 64,
        prompt_cache_metadata=EngramViewPromptCacheMetadata.from_parent(record),
        lines=(EngramViewLine(line_id="summary", text="Authorized view summary."),),
        sections=(),
        references=(),
        token_estimate=4,
        token_reduction_percent=50,
        codec_decision="json",
        status="generated",
        pin_state="pin_set",
    )


@dataclass
class FakeBrain:
    record: EngramRecord
    curate_commands: list[EngramCommand] = field(default_factory=list)
    proposals: list[ProposeEngramInput] = field(default_factory=list)
    get_ids: list[str] = field(default_factory=list)
    queries: list[EngramQuery | None] = field(default_factory=list)
    view_requests: list[EngramViewRequest] = field(default_factory=list)
    focus_requests: list[FocusEngramViewRequest] = field(default_factory=list)
    closed: int = 0
    missing: bool = False
    view: EngramViewIndex | None = None
    curate_error: Exception | None = None
    propose_error: Exception | None = None
    get_error: Exception | None = None
    query_error: Exception | None = None
    view_error: Exception | None = None
    focus_error: Exception | None = None

    async def curate_engram(self, command: EngramCommand) -> EngramRecord:
        self.curate_commands.append(command)
        if self.curate_error is not None:
            raise self.curate_error
        return self.record

    async def propose_engram(self, proposal: ProposeEngramInput) -> EngramRecord:
        self.proposals.append(proposal)
        if self.propose_error is not None:
            raise self.propose_error
        return self.record

    async def get_engram(self, *, engram_id: str, scope: SearchScope) -> EngramRecord | None:
        del scope
        self.get_ids.append(engram_id)
        if self.get_error is not None:
            raise self.get_error
        return None if self.missing else self.record

    async def get_engram_view(self, request: EngramViewRequest) -> EngramViewIndex | None:
        self.view_requests.append(request)
        if self.view_error is not None:
            raise self.view_error
        return self.view

    async def focus_engram_view(self, request: FocusEngramViewRequest) -> EngramViewFocusResponse:
        self.focus_requests.append(request)
        if self.focus_error is not None:
            raise self.focus_error
        if self.view is None:
            raise RuntimeError("Engram View not found")
        return EngramViewFocusResponse(line=self.view.lines[0])

    async def query_engrams(self, query: EngramQuery | None = None) -> AsyncIterator[EngramRecord]:
        self.queries.append(query)
        if self.query_error is not None:
            raise self.query_error
        yield self.record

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


def test_curate_validates_local_file_then_forwards_operator_token(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    brain = FakeBrain(_record())
    client_calls = _install_client(monkeypatch, brain)
    command = _command()
    input_path = tmp_path / "engram.json"
    input_path.write_text(command.model_dump_json(), encoding="utf-8")

    result = _invoke(
        [
            "memory",
            "engrams",
            "curate",
            "--input",
            str(input_path),
            "--token",
            "operator-bearer",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert brain.curate_commands == [command]
    assert brain.closed == 1
    assert client_calls == [("local", None, "operator-bearer")]


def test_propose_forwards_authenticated_input_without_curating_or_rendering_markdown(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    proposal = _proposal()
    brain = FakeBrain(_proposal_record())
    client_calls = _install_client(monkeypatch, brain)
    input_path = tmp_path / "proposal.json"
    input_path.write_text(proposal.model_dump_json(), encoding="utf-8")

    result = _invoke(
        [
            "memory",
            "engrams",
            "propose",
            "--input",
            str(input_path),
            "--profile",
            "remote",
            "--url",
            "brain.example:50051",
            "--token",
            "operator-bearer",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert brain.proposals == [proposal]
    assert brain.curate_commands == []
    assert brain.closed == 1
    assert client_calls == [("remote", "brain.example:50051", "operator-bearer")]
    assert json.loads(result.output) == {
        "engram_id": str(brain.record.engram_id),
        "revision": 1,
        "kind": "runbook",
        "materialization_state": "draft",
        "governance_state": "review_required",
    }
    assert proposal.markdown not in result.output


def test_curate_rejects_malformed_input_before_brain_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    input_path = tmp_path / "invalid.json"
    input_path.write_text('{"markdown": "untrusted markdown"}', encoding="utf-8")
    calls: list[object] = []

    def unexpected_client(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("Brain client must not be constructed")

    from contextunity.cli import client as cli_client

    monkeypatch.setattr(cli_client, "create_cli_client", unexpected_client)

    result = _invoke(["memory", "engrams", "curate", "--input", str(input_path)])

    assert result.exit_code != 0
    assert "valid Engram command" in result.output
    assert "untrusted markdown" not in result.output
    assert calls == []


def test_curate_rejects_oversize_input_before_brain_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    input_path = tmp_path / "oversize.json"
    input_path.write_bytes(b"x" * (1024 * 1024 + 1))
    calls: list[object] = []

    def unexpected_client(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("Brain client must not be constructed")

    from contextunity.cli import client as cli_client

    monkeypatch.setattr(cli_client, "create_cli_client", unexpected_client)

    result = _invoke(["memory", "engrams", "curate", "--input", str(input_path)])

    assert result.exit_code != 0
    assert "1 MiB local safety limit" in result.output
    assert calls == []


def test_curate_rejects_non_utf8_input_before_brain_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    input_path = tmp_path / "invalid-utf8.json"
    input_path.write_bytes(b"\xff")
    calls: list[object] = []

    def unexpected_client(*args: object, **kwargs: object) -> object:
        calls.append((args, kwargs))
        raise AssertionError("Brain client must not be constructed")

    from contextunity.cli import client as cli_client

    monkeypatch.setattr(cli_client, "create_cli_client", unexpected_client)

    result = _invoke(["memory", "engrams", "curate", "--input", str(input_path)])

    assert result.exit_code != 0
    assert "--input must be UTF-8" in result.output
    assert calls == []


def test_curate_rejects_missing_file_without_leaking_path_or_constructing_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    missing_path = tmp_path / "secret-engram.json"
    brain = FakeBrain(_record())
    client_calls = _install_client(monkeypatch, brain)

    result = _invoke(["memory", "engrams", "curate", "--input", str(missing_path)])

    assert result.exit_code != 0
    assert "--input must name a readable file" in result.output
    assert str(missing_path) not in result.output
    assert "secret-engram.json" not in result.output
    assert client_calls == []


def test_curate_rejects_unreadable_file_without_leaking_error_or_constructing_client(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    input_path = tmp_path / "engram.json"
    input_path.write_text(_command().model_dump_json(), encoding="utf-8")
    brain = FakeBrain(_record())
    client_calls = _install_client(monkeypatch, brain)

    real_open = Path.open

    def unreadable_open(path: Path, *args: object, **kwargs: object) -> IO[str]:
        del args, kwargs
        if path != input_path:  # the stored credentials file stays readable as text
            return real_open(path, "r", encoding="utf-8")
        raise OSError("secret local read failure")

    monkeypatch.setattr(Path, "open", unreadable_open)

    result = _invoke(["memory", "engrams", "curate", "--input", str(input_path)])

    assert result.exit_code != 0
    assert "Could not read --input" in result.output
    assert "secret local read failure" not in result.output
    assert str(input_path) not in result.output
    assert client_calls == []


def test_list_uses_bounded_query_and_closes_client(monkeypatch: pytest.MonkeyPatch) -> None:
    brain = FakeBrain(_record())
    client_calls = _install_client(monkeypatch, brain)

    result = _invoke(["memory", "engrams", "list", "--limit", "1", "--token", "operator-bearer", "--json"])

    assert result.exit_code == 0, result.output
    assert brain.queries == [EngramQuery(limit=1)]
    assert brain.closed == 1
    assert str(brain.record.engram_id) in result.output
    assert client_calls == [("local", None, "operator-bearer")]


def test_show_missing_engram_is_nonzero_and_closes_client(monkeypatch: pytest.MonkeyPatch) -> None:
    brain = FakeBrain(_record(), missing=True)
    client_calls = _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "show",
            "--engram-id",
            str(uuid4()),
            "--scope-mode",
            "tenant",
            "--token",
            "operator-bearer",
        ]
    )

    assert result.exit_code != 0
    assert "Engram unavailable or not found." in result.output
    assert len(brain.get_ids) == 1
    assert brain.closed == 1
    assert client_calls == [("local", None, "operator-bearer")]


def test_show_renders_authorized_record(monkeypatch: pytest.MonkeyPatch) -> None:
    brain = FakeBrain(_record())
    _install_client(monkeypatch, brain)
    engram_id = str(uuid4())

    result = _invoke(
        [
            "memory",
            "engrams",
            "show",
            "--engram-id",
            engram_id,
            "--scope-mode",
            "tenant",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert brain.get_ids == [engram_id]
    assert str(brain.record.engram_id) in result.output
    assert brain.closed == 1


def test_view_renders_the_authorized_typed_projection(monkeypatch: pytest.MonkeyPatch) -> None:
    record = _record()
    view = _view(record)
    brain = FakeBrain(record, view=view)
    client_calls = _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "view",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
            "--token",
            "operator-bearer",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"kind": "view", "view": view.model_dump(mode="json")}
    assert brain.view_requests == [
        EngramViewRequest(
            engram_id=record.engram_id,
            scope=SearchScope(mode="exact", path="system"),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
        )
    ]
    assert brain.focus_requests == []
    assert brain.closed == 1
    assert client_calls == [("local", None, "operator-bearer")]


def test_focus_uses_the_typed_view_request_and_renders_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    record = _record()
    brain = FakeBrain(record, view=_view(record))
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "focus",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
            "--line-id",
            "summary",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "kind": "focus",
        "line": {"line_id": "summary", "text": "Authorized view summary."},
    }
    assert brain.focus_requests == [
        FocusEngramViewRequest(
            engram_id=record.engram_id,
            scope=SearchScope(mode="exact", path="system"),
            expected_revision=record.revision,
            expected_source_hash=record.source_hash,
            expected_content_hash=record.content_hash,
            line_id="summary",
        )
    ]
    assert brain.closed == 1


def test_view_unavailable_projection_falls_back_to_a_fresh_authorized_markdown_record(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _record()
    brain = FakeBrain(record, view=None)
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "view",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"kind": "markdown", "record": record.model_dump(mode="json")}
    assert brain.get_ids == [str(record.engram_id), str(record.engram_id)]
    assert len(brain.view_requests) == 1
    assert brain.focus_requests == []
    assert brain.closed == 1


def test_focus_unavailable_projection_falls_back_without_calling_focus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record = _record()
    brain = FakeBrain(record, view=None)
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "focus",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
            "--line-id",
            "summary",
            "--json",
        ]
    )

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {"kind": "markdown", "record": record.model_dump(mode="json")}
    assert brain.get_ids == [str(record.engram_id), str(record.engram_id)]
    assert len(brain.view_requests) == 1
    assert brain.focus_requests == []
    assert brain.closed == 1


@pytest.mark.parametrize("error", ["Brain RPC failed secret", "PERMISSION_DENIED secret"])
def test_view_rpc_or_denial_error_is_fail_closed_without_markdown_fallback(
    monkeypatch: pytest.MonkeyPatch, error: str
) -> None:
    record = _record()
    brain = FakeBrain(record, view_error=RuntimeError(error))
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "view",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
        ]
    )

    assert result.exit_code != 0
    assert error not in result.output
    assert record.markdown not in result.output
    assert len(brain.view_requests) == 1
    assert brain.focus_requests == []
    assert brain.get_ids == [str(record.engram_id)]
    assert brain.closed == 1


@pytest.mark.parametrize("error", ["Brain RPC failed secret", "PERMISSION_DENIED secret"])
def test_focus_rpc_or_denial_error_is_fail_closed_without_markdown_fallback(
    monkeypatch: pytest.MonkeyPatch, error: str
) -> None:
    record = _record()
    brain = FakeBrain(record, view=_view(record), focus_error=RuntimeError(error))
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "focus",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "exact",
            "--scope-path",
            "system",
            "--line-id",
            "summary",
        ]
    )

    assert result.exit_code != 0
    assert error not in result.output
    assert record.markdown not in result.output
    assert len(brain.view_requests) == 1
    assert len(brain.focus_requests) == 1
    assert brain.get_ids == [str(record.engram_id)]
    assert brain.closed == 1


def test_view_denial_is_fail_closed_without_markdown_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    record = _record()
    brain = FakeBrain(record, get_error=RuntimeError("PERMISSION_DENIED secret"))
    _install_client(monkeypatch, brain)

    result = _invoke(
        [
            "memory",
            "engrams",
            "view",
            "--engram-id",
            str(record.engram_id),
            "--scope-mode",
            "tenant",
        ]
    )

    assert result.exit_code != 0
    assert "PERMISSION_DENIED secret" not in result.output
    assert brain.view_requests == []
    assert brain.focus_requests == []
    assert brain.closed == 1


@pytest.mark.parametrize("operation", ["curate", "propose", "list", "show"])
def test_engram_rpc_failures_close_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, operation: str) -> None:
    brain = FakeBrain(_record())
    client_calls = _install_client(monkeypatch, brain)
    failure = RuntimeError("secret Brain failure")
    if operation == "curate":
        input_path = tmp_path / "engram.json"
        input_path.write_text(_command().model_dump_json(), encoding="utf-8")
        brain.curate_error = failure
        arguments = ["memory", "engrams", "curate", "--input", str(input_path), "--token", "operator-bearer"]
    elif operation == "propose":
        input_path = tmp_path / "proposal.json"
        input_path.write_text(_proposal().model_dump_json(), encoding="utf-8")
        brain.propose_error = failure
        arguments = ["memory", "engrams", "propose", "--input", str(input_path), "--token", "operator-bearer"]
    elif operation == "list":
        brain.query_error = failure
        arguments = ["memory", "engrams", "list", "--token", "operator-bearer"]
    else:
        brain.get_error = failure
        arguments = [
            "memory",
            "engrams",
            "show",
            "--engram-id",
            str(uuid4()),
            "--scope-mode",
            "tenant",
            "--token",
            "operator-bearer",
        ]

    result = _invoke(arguments)

    assert result.exit_code != 0
    assert "secret Brain failure" not in result.output
    assert brain.closed == 1
    assert client_calls == [("local", None, "operator-bearer")]
