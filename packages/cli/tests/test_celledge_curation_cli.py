"""Operator CellEdge curation commands and the local-up Brain embedding opt-in."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from contextunity.cli import client as cli_client
from contextunity.cli.local.env import build_service_env
from contextunity.cli.local.runtime_env import apply_runtime_env_overrides, build_runtime_env_overrides
from contextunity.cli.main import app
from contextunity.core.cell_edges import (
    CellEdgeBatchItem,
    CellEdgeBatchResult,
    CellEdgeCodecError,
    CellEdgeFault,
    CellEdgeFaultCode,
    CellEdgeProjection,
    CellEdgeReviewInput,
    CellGraphTraversal,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    TraverseCellGraphInput,
)
from contextunity.core.exceptions import ConfigurationError, PlatformServiceError, SecurityError
from typer.testing import CliRunner

_GATE = "CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED"
_EDGES = ("memory", "engrams", "edges")
_CELL_ID = UUID("00000000-0000-4000-8000-000000000001")
_OTHER_CELL_ID = UUID("00000000-0000-4000-8000-000000000002")
_NOT_REVIEWED = CellEdgeReviewInput(review_state="not_required")
_NOW = datetime(2026, 1, 1, tzinfo=UTC)

_CREATE = CreateCellEdgesInput(
    tenant_id="tenant-a",
    mutations=(
        CreateCellEdgeMutation(
            command_id=uuid4(),
            source_cell_id=_CELL_ID,
            target_cell_id=uuid4(),
            relation=CellRelation.SUPPORTS,
            weight=0.5,
            evidence_refs=(),
            review=_NOT_REVIEWED,
        ),
    ),
)
_REVISE = ReviseCellEdgesInput(
    tenant_id="tenant-a",
    mutations=(
        ReviseCellEdgeMutation(
            command_id=uuid4(),
            edge_id=uuid4(),
            expected_revision_id=uuid4(),
            weight=0.75,
            evidence_refs=(),
            review=_NOT_REVIEWED,
        ),
    ),
)
_APPLIED_EDGE = CellEdgeProjection(
    tenant_id="tenant-a",
    edge_id=uuid4(),
    revision_id=uuid4(),
    revision_number=1,
    source_cell_id=_CELL_ID,
    target_cell_id=uuid4(),
    relation=CellRelation.SUPPORTS,
    weight=0.5,
    evidence_refs=(),
    review=_NOT_REVIEWED,
    origin="api",
    created_at=_NOW,
    updated_at=_NOW,
)
_APPLIED = CellEdgeBatchResult(
    decision="applied",
    items=(CellEdgeBatchItem(input_index=0, status="created", edge=_APPLIED_EDGE),),
)
_REJECTED = CellEdgeBatchResult(
    decision="rejected",
    items=(
        CellEdgeBatchItem(
            input_index=0,
            status="rejected",
            fault=CellEdgeFault(code=CellEdgeFaultCode.REVISION_CONFLICT),
        ),
    ),
)
_TOPOLOGY = CellGraphTraversal(nodes=(), edges=(), truncated=False)
_INSPECT = TraverseCellGraphInput.model_validate(
    {
        "tenant_id": "tenant-a",
        "entrypoint_ids": [_CELL_ID],
        "scope": {"mode": "tenant"},
        "max_hops": 1,
        "limit": 100,
    }
)
_INSPECT_SELECTED = TraverseCellGraphInput.model_validate(
    {
        "tenant_id": "tenant-a",
        "entrypoint_ids": [_CELL_ID, _OTHER_CELL_ID],
        "scope": {"mode": "descendants", "path": "project.edges", "max_depth": 2},
        "max_hops": 3,
        "limit": 7,
    }
)
_INSPECT_SELECTORS = (
    *("--cell-id", str(_OTHER_CELL_ID)),
    *("--scope-mode", "descendants", "--scope-path", "project.edges", "--scope-max-depth", "2"),
    *("--max-hops", "3", "--limit", "7"),
)


@dataclass
class EdgeBrain:
    """SDK-boundary fake recording typed requests, client selectors, and closure."""

    batch: CellEdgeBatchResult = field(default_factory=_APPLIED.model_copy)
    error: Exception | None = None
    requests: list[object] = field(default_factory=list)
    clients: list[tuple[str | None, str | None, str | None, str | None]] = field(default_factory=list)
    closed: int = 0

    def create_client(
        self, *, profile: str | None, tenant: str | None, url: str | None, token: str | None
    ) -> EdgeBrain:
        self.clients.append((profile, tenant, url, token))
        return self

    def brain(self) -> EdgeBrain:
        return self

    def _record(self, request: object) -> None:
        self.requests.append(request)
        if self.error is not None:
            raise self.error

    async def create_cell_edges(self, request: CreateCellEdgesInput) -> CellEdgeBatchResult:
        self._record(request)
        return self.batch

    async def revise_cell_edges(self, request: ReviseCellEdgesInput) -> CellEdgeBatchResult:
        self._record(request)
        return self.batch

    async def traverse_cell_graph(self, request: TraverseCellGraphInput) -> CellGraphTraversal:
        self._record(request)
        return _TOPOLOGY

    async def close(self) -> None:
        self.closed += 1


@pytest.fixture
def brain(monkeypatch: pytest.MonkeyPatch) -> EdgeBrain:
    fake = EdgeBrain()
    monkeypatch.setattr(cli_client, "create_cli_client", fake.create_client)
    return fake


def _arguments(operation: str, tmp_path: Path) -> list[str]:
    if operation == "inspect":
        return [*_EDGES, "inspect", "--tenant", "tenant-a", "--cell-id", str(_CELL_ID)]
    path = tmp_path / "batch.json"
    _ = path.write_text((_CREATE if operation == "create" else _REVISE).model_dump_json(), encoding="utf-8")
    return [*_EDGES, operation, "--input", str(path)]


@pytest.mark.parametrize(
    ("operation", "options", "expected_request", "expected_output"),
    [
        pytest.param("create", (), _CREATE, _APPLIED, id="create"),
        pytest.param("revise", (), _REVISE, _APPLIED, id="revise"),
        pytest.param("inspect", (), _INSPECT, _TOPOLOGY, id="inspect-defaults"),
        pytest.param("inspect", _INSPECT_SELECTORS, _INSPECT_SELECTED, _TOPOLOGY, id="inspect-selectors"),
    ],
)
def test_edge_command_forwards_typed_request_and_operator_identity(
    brain: EdgeBrain,
    tmp_path: Path,
    operation: str,
    options: tuple[str, ...],
    expected_request: object,
    expected_output: CellEdgeBatchResult | CellGraphTraversal,
) -> None:
    selectors = ["--profile", "remote", "--url", "brain.example:50051", "--token-file", "-", "--json"]

    result = CliRunner().invoke(app, [*_arguments(operation, tmp_path), *options, *selectors], input="operator-bearer")

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == expected_output.model_dump(mode="json")
    assert brain.requests == [expected_request]
    assert brain.clients == [("remote", "tenant-a", "brain.example:50051", "operator-bearer")]
    assert brain.closed == 1


@pytest.mark.parametrize(
    ("operation", "expected"),
    [
        ("create", ("applied", str(_APPLIED_EDGE.edge_id), str(_APPLIED_EDGE.revision_id))),
        ("revise", ("applied", str(_APPLIED_EDGE.edge_id), str(_APPLIED_EDGE.revision_id))),
        ("inspect", ("nodes", "edges", "truncated")),
    ],
)
def test_default_output_shows_the_result(
    brain: EdgeBrain, tmp_path: Path, operation: str, expected: tuple[str, ...]
) -> None:
    result = CliRunner().invoke(app, _arguments(operation, tmp_path))

    assert result.exit_code == 0, result.output
    assert [text for text in expected if text not in result.stdout] == []
    assert len(brain.requests) == 1


@pytest.mark.parametrize("operation", ["create", "revise"])
def test_rejected_batch_reports_typed_fault_and_exits_nonzero(brain: EdgeBrain, tmp_path: Path, operation: str) -> None:
    brain.batch = _REJECTED

    result = CliRunner().invoke(app, [*_arguments(operation, tmp_path), "--json"])

    assert result.exit_code == 1
    assert json.loads(result.output) == _REJECTED.model_dump(mode="json")
    assert brain.closed == 1


@pytest.mark.parametrize("operation", ["create", "revise", "inspect"])
@pytest.mark.parametrize(
    "error",
    [
        SecurityError("token is not authorized"),
        PlatformServiceError("Brain is unreachable"),
        ConfigurationError("No operator token found"),
        CellEdgeCodecError("wire payload exceeds limit"),
    ],
    ids=["denied", "transport", "credentials", "codec"],
)
def test_expected_failure_reports_one_diagnostic_and_closes_the_client(
    brain: EdgeBrain, tmp_path: Path, operation: str, error: Exception
) -> None:
    brain.error = error

    result = CliRunner().invoke(app, _arguments(operation, tmp_path))

    assert result.exit_code == 1
    assert isinstance(result.exception, SystemExit)
    assert result.stdout == ""
    assert result.stderr == f"CellEdge request failed: {error}\n"
    assert brain.closed == 1


@pytest.mark.parametrize("operation", ["create", "revise"])
@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        pytest.param("batch.json", None, "readable file", id="missing"),
        pytest.param("x" * 300, None, "Could not read", id="os-error"),
        pytest.param("batch.json", b"\xff\xfe", "UTF-8", id="non-utf8"),
        pytest.param("batch.json", b"x" * (1024 * 1024 + 1), "1 MiB", id="oversize"),
        pytest.param("batch.json", b'{"tenant_id": "raw-secret"}', "not a valid CellEdge", id="invalid-contract"),
        pytest.param(
            "batch.json", b'{"tenant_id": "raw-secret", "mutations": []}', "not a valid CellEdge", id="empty-batch"
        ),
    ],
)
def test_invalid_batch_file_is_rejected_before_any_client(
    brain: EdgeBrain, tmp_path: Path, operation: str, name: str, content: bytes | None, message: str
) -> None:
    path = tmp_path / name
    if content is not None:
        _ = path.write_bytes(content)

    result = CliRunner().invoke(app, [*_EDGES, operation, "--input", str(path)])

    assert result.exit_code == 2
    assert message in result.output
    assert "raw-secret" not in result.output
    assert brain.clients == []


@pytest.mark.parametrize("operation", ["create", "revise"])
def test_coercible_weight_is_rejected_before_any_client(brain: EdgeBrain, tmp_path: Path, operation: str) -> None:
    arguments = _arguments(operation, tmp_path)
    path = tmp_path / "batch.json"
    valid = path.read_text(encoding="utf-8")
    coercible = re.sub(r'"weight":([0-9.]+)', r'"weight":"\1"', valid)
    assert coercible != valid
    _ = path.write_text(coercible, encoding="utf-8")

    result = CliRunner().invoke(app, arguments)

    assert result.exit_code == 2
    assert "not a valid CellEdge" in result.output
    assert brain.clients == []


@pytest.mark.parametrize(
    "selector",
    [
        ["--scope-mode", "exact"],
        ["--scope-mode", "descendants", "--scope-path", "project"],
        ["--cell-id", "not-a-uuid"],
        ["--max-hops", "6"],
        ["--limit", "0"],
    ],
    ids=["exact-without-path", "descendants-without-depth", "cell-id", "hops", "limit"],
)
def test_invalid_inspection_is_rejected_before_any_client(
    brain: EdgeBrain, tmp_path: Path, selector: list[str]
) -> None:
    result = CliRunner().invoke(app, [*_arguments("inspect", tmp_path), *selector])

    assert result.exit_code == 2
    assert "invalid CellEdge inspection request" in result.output
    assert brain.clients == []


@pytest.mark.parametrize(
    ("operator_env", "config_file", "content"),
    [
        pytest.param(None, ".env", "", id="unset"),
        pytest.param("true", ".env", "", id="env-opt-in"),
        pytest.param("false", ".env", "", id="env-opt-out"),
        pytest.param(None, ".env", f"{_GATE}=true\n", id="dotenv-opt-in"),
        pytest.param(None, "brain.yml", "embedding_enrichment:\n  enabled: true\n", id="yaml-opt-in"),
    ],
)
def test_local_up_leaves_the_embedding_gate_to_the_operator(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    operator_env: str | None,
    config_file: str,
    content: str,
) -> None:
    """A file opt-in reaches Brain because no injected override shadows it."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("PYTHON_DOTENV_DISABLED", raising=False)  # root conftest disables dotenv loading
    # Setting the key first makes monkeypatch remove any value dotenv loads into the process.
    monkeypatch.setenv(_GATE, operator_env or "")
    if operator_env is None:
        monkeypatch.delenv(_GATE)
    _ = (tmp_path / config_file).write_text(content, encoding="utf-8")

    assert build_service_env().get(_GATE) == operator_env

    overrides = build_runtime_env_overrides()
    assert _GATE not in overrides
    for name in overrides:
        monkeypatch.setenv(name, "")
    before = os.environ.get(_GATE)
    apply_runtime_env_overrides()
    assert os.environ.get(_GATE) == before
    assert {name: os.environ[name] for name in overrides} == overrides
