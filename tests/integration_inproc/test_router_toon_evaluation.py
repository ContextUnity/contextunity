"""Evaluation-only standard-TOON receipts over authorized Router Brain results."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Literal, TypedDict
from uuid import UUID

import pytest
from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import EngramViewConfig
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import BrainClient, ContextToken, TokenBuilder
from contextunity.core.cell_edges import (
    CellEdgeReviewInput,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
)
from contextunity.core.config import get_core_config
from contextunity.core.narrowing import as_json_dict, as_json_dict_list, as_str
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonValue, is_json_value
from contextunity.router.cortex.compiler.platform_tools.brain.executors import brain_traverse_cell_graph_executor
from contextunity.router.cortex.compiler.platform_tools.brain.read_engram import brain_get_engram_executor
from contextunity.router.cortex.compiler.platform_tools.brain.read_search import brain_search_executor
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainGetEngramConfig,
    BrainSearchConfig,
    BrainTraverseCellGraphConfig,
)
from contextunity.router.cortex.types.state import GraphState, is_graph_state
from contextunity.router.toon_evaluation import (
    TOON_EVAL_RESPONSE_MODEL,
    ProviderAnswer,
    ToolScenario,
    ToonCandidateAdapter,
    ToonEvaluationReceipt,
    aggregate_no_promotion,
    evaluate_authorized_result,
    evaluate_paired_scenarios,
)

from services.brain.tests.engram_evidence_test_support import engram_command, source_cell_id
from tests.integration.brain.engram_test_support import brain_server, brain_service, engram_config

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_ROOT = Path(__file__).parents[2]
_RUNNER = _ROOT / "services/router/tests/toon_reference/runner.mjs"
_MANIFEST = _ROOT / "services/router/tests/fixtures/toon_eval_scenarios.json"


def official_corpus_passes() -> bool:
    completed = subprocess.run(
        ["node", str(_RUNNER), "corpus"], capture_output=True, text=True, check=False, timeout=30
    )
    return completed.returncode == 0


class _RecordingGateway:
    def __init__(self, answers: dict[str, JsonValue]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, str, str]] = []

    def ask(self, *, representation: Literal["json", "toon"], payload: str, scenario_id: str) -> ProviderAnswer:
        self.calls.append((representation, payload, scenario_id))
        return ProviderAnswer(
            response_model=TOON_EVAL_RESPONSE_MODEL,
            input_tokens=100 if representation == "json" else 60,
            answer=self.answers[scenario_id],
        )


class _ScenarioRequired(TypedDict):
    id: str
    tool: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"]
    shape: Literal["engram", "search", "graph"]
    path: str


class _Scenario(_ScenarioRequired, total=False):
    expected: JsonValue
    expected_fixture: Literal["source_cell_id"]


def _state(token: ContextToken, dynamic: dict[str, object] | None = None) -> GraphState:
    state: dict[str, object] = {
        "messages": [],
        "metadata": {},
        "tenant_id": "tenant-a",
        "session_id": "",
        "platform": "test",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": None,
        "_start_ts": 0.0,
        "__token__": token,
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_last_node": "",
        "_raw_output": "",
        "dynamic": dynamic or {},
    }
    assert is_graph_state(state)
    return state


def _node(command: str, value: JsonValue) -> JsonValue:
    completed = subprocess.run(
        ["node", str(_RUNNER), command], input=json_dumps(value), text=True, capture_output=True, check=True, timeout=30
    )
    decoded = json_loads(completed.stdout)
    assert is_json_value(decoded)
    return decoded


def official_adapter() -> ToonCandidateAdapter:
    def encode(value: JsonValue) -> str:
        output = _node("encode", value)
        toon = as_str(as_json_dict(output).get("toon"))
        assert toon
        return toon

    def decode(toon: str) -> JsonValue:
        output = _node("decode", {"toon": toon})
        decoded = as_json_dict(output)
        assert "value" in decoded
        return decoded["value"]

    return ToonCandidateAdapter(encode=encode, decode=decode)


def _json_result(value: object) -> JsonValue:
    decoded = json_loads(json_dumps(value))
    assert is_json_value(decoded)
    return decoded


def _at_path(value: JsonValue, path: str) -> JsonValue:
    if path == "view_line_texts":
        view = as_json_dict(as_json_dict(value).get("view"))
        return [as_str(row.get("text")) for row in as_json_dict_list(view.get("lines"))]
    if path == "results_ids":
        return [as_str(row.get("id")) for row in as_json_dict_list(as_json_dict(value).get("results"))[:2]]
    if path == "neighbor_ids":
        nodes = as_json_dict_list(as_json_dict(value).get("nodes"))
        return [as_str(node.get("cell_id")) for node in nodes[1:]]
    current = value
    for part in path.split("."):
        if isinstance(current, list):
            assert len(current) > int(part), {"path": path, "length": len(current)}
            current = current[int(part)]
        else:
            assert isinstance(current, dict)
            current = current[part]
    return current


def _scenarios() -> list[_Scenario]:
    raw = as_json_dict(json_loads(_MANIFEST.read_text(encoding="utf-8")))
    scenarios: list[_Scenario] = []
    for item in as_json_dict_list(raw.get("scenarios")):
        scenario_id = as_str(item.get("id"))
        tool = as_str(item.get("tool"))
        shape = as_str(item.get("shape"))
        path = as_str(item.get("path"))
        assert scenario_id and path
        if tool == "brain_get_engram":
            typed_tool: Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"] = tool
        elif tool == "brain_search":
            typed_tool = tool
        else:
            assert tool == "brain_traverse_cell_graph"
            typed_tool = tool
        if shape == "engram":
            typed_shape: Literal["engram", "search", "graph"] = shape
        elif shape == "search":
            typed_shape = shape
        else:
            assert shape == "graph"
            typed_shape = shape
        scenario: _Scenario = {"id": scenario_id, "tool": typed_tool, "shape": typed_shape, "path": path}
        if "expected_fixture" in item:
            assert item["expected_fixture"] == "source_cell_id"
            scenario["expected_fixture"] = "source_cell_id"
        else:
            assert "expected" in item
            scenario["expected"] = item["expected"]
        scenarios.append(scenario)
    return scenarios


async def capture_authorized_tool_scenarios(
    tmp_path: Path, brain_grpc_addr: str, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> tuple[ToolScenario, ...]:
    """Capture the frozen manifest through the admitted in-process Router tool seam."""
    router_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write"),
        allowed_tenants=("tenant-a",),
        user_id="router-toon-user",
        ttl_s=3600.0,
    )
    search_ids = tuple(UUID(f"40000000-0000-4000-8000-00000000000{index}") for index in range(1, 5))
    graph_source = UUID("10000000-0000-4000-8000-000000000001")
    graph_target = UUID("20000000-0000-4000-8000-000000000002")
    graph_target_two = UUID("30000000-0000-4000-8000-000000000003")
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    async with BrainClient(host=brain_grpc_addr, token=router_token) as client:
        for index, cell_id in enumerate(search_ids, start=1):
            content = (
                "toon evaluation search content 1"
                if index in (3, 4)
                else f"toon evaluation search marker {('one' if index == 1 else 'two')}"
            )
            await client.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="chunk",
                content=content,
                user_id="router-toon-user",
                scope_path="system.toon_eval",
            )
        for cell_id in (graph_source, graph_target, graph_target_two):
            await client.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content=f"toon evaluation graph {cell_id}",
                user_id="router-toon-user",
                scope_path="system.toon_eval",
            )
        created = await client.create_cell_edges(
            CreateCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=UUID("30000000-0000-4000-8000-000000000003"),
                        source_cell_id=graph_source,
                        target_cell_id=graph_target,
                        relation=CellRelation.SUPPORTS,
                        weight=0.75,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                    CreateCellEdgeMutation(
                        command_id=UUID("40000000-0000-4000-8000-000000000004"),
                        source_cell_id=graph_source,
                        target_cell_id=graph_target_two,
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            )
        )
    assert created.decision == "applied", created.model_dump()
    results: dict[str, JsonValue] = {}
    for index, query in enumerate(("marker one", "marker two", "content 1", "marker one"), start=1):
        results[f"search-{index:02}"] = _json_result(
            await brain_search_executor(
                _state(router_token, {"query": f"toon evaluation search {query}"}),
                BrainSearchConfig(top_k=3, collection="manual", scope_path="system.toon_eval", scope_match="exact"),
            )
        )
    for index in range(1, 5):
        results[f"graph-{index:02}"] = _json_result(
            await brain_traverse_cell_graph_executor(
                _state(router_token, {"cell_edge_entrypoint_ids": [str(graph_source)]}),
                BrainTraverseCellGraphConfig(scope_path="system.toon_eval", scope_match="exact", max_hops=1, limit=10),
            )
        )
    config = engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    config.security.platform_secret = "test-secret-1234"
    set_core_config(config)
    store = SqliteBrainStore(str(tmp_path / "toon-evaluation.sqlite3"), vector_dim=8)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("test-project"),
        user_id="user-a",
        ttl_s=60,
    )
    source_id = await source_cell_id(store)
    try:
        async with brain_server(brain_service(store), config) as host:
            monkeypatch.setattr(get_core_config(), "brain_url", host)
            async with BrainClient(
                host=host,
                token=token,
                tenant_id="tenant-a",
                auth_backend=HmacBackend("test-project", project_secret="test-secret-1234"),
            ) as client:
                curated = await client.curate_engram(
                    engram_command(source_id, markdown="# TOON evaluation runbook\n\nOrdered second line")
                )
            for index in range(1, 5):
                results[f"engram-{index:02}"] = _json_result(
                    await brain_get_engram_executor(_state(token), BrainGetEngramConfig(engram_id=curated.engram_id))
                )
    finally:
        reset_core_config()
    paired: list[ToolScenario] = []
    for scenario in _scenarios():
        expected = str(source_id) if scenario.get("expected_fixture") == "source_cell_id" else scenario.get("expected")
        assert expected is not None
        result = results[scenario["id"]]
        assert _at_path(result, scenario["path"]) == expected
        paired.append(
            ToolScenario(
                scenario_id=scenario["id"],
                tool_name=scenario["tool"],
                shape=scenario["shape"],
                result=result,
                expected_answer=expected,
            )
        )
    return tuple(paired)


@pytest.mark.asyncio
async def test_authorized_router_brain_results_have_standard_toon_receipts(
    tmp_path: Path, brain_grpc_addr: str, token_builder: TokenBuilder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the real Router executors; receipts retain no authorized payload."""
    router_token = token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "brain:write"),
        allowed_tenants=("tenant-a",),
        user_id="router-toon-user",
        ttl_s=3600.0,
    )
    search_ids = tuple(UUID(f"40000000-0000-4000-8000-00000000000{index}") for index in range(1, 5))
    graph_source = UUID("10000000-0000-4000-8000-000000000001")
    graph_target = UUID("20000000-0000-4000-8000-000000000002")
    graph_target_two = UUID("30000000-0000-4000-8000-000000000003")
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    async with BrainClient(host=brain_grpc_addr, token=router_token) as client:
        for index, cell_id in enumerate(search_ids, start=1):
            content = (
                "toon evaluation search content 1"
                if index in (3, 4)
                else f"toon evaluation search marker {('one' if index == 1 else 'two')}"
            )
            await client.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="chunk",
                content=content,
                user_id="router-toon-user",
                scope_path="system.toon_eval",
            )
        for cell_id in (graph_source, graph_target, graph_target_two):
            await client.upsert_cell(
                tenant_id="tenant-a",
                cell_id=str(cell_id),
                cell_kind="concept",
                content=f"toon evaluation graph {cell_id}",
                user_id="router-toon-user",
                scope_path="system.toon_eval",
            )
        created = await client.create_cell_edges(
            CreateCellEdgesInput(
                tenant_id="tenant-a",
                mutations=(
                    CreateCellEdgeMutation(
                        command_id=UUID("30000000-0000-4000-8000-000000000003"),
                        source_cell_id=graph_source,
                        target_cell_id=graph_target,
                        relation=CellRelation.SUPPORTS,
                        weight=0.75,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                    CreateCellEdgeMutation(
                        command_id=UUID("40000000-0000-4000-8000-000000000004"),
                        source_cell_id=graph_source,
                        target_cell_id=graph_target_two,
                        relation=CellRelation.SUPPORTS,
                        weight=0.5,
                        evidence_refs=(),
                        review=CellEdgeReviewInput(review_state="not_required"),
                    ),
                ),
            )
        )
    assert created.decision == "applied", created.model_dump()
    results: dict[str, JsonValue] = {}
    search_queries = ("marker one", "marker two", "content 1", "marker one")
    for index, query in enumerate(search_queries, start=1):
        results[f"search-{index:02}"] = _json_result(
            await brain_search_executor(
                _state(router_token, {"query": f"toon evaluation search {query}"}),
                BrainSearchConfig(top_k=3, collection="manual", scope_path="system.toon_eval", scope_match="exact"),
            )
        )
    for index in range(1, 5):
        results[f"graph-{index:02}"] = _json_result(
            await brain_traverse_cell_graph_executor(
                _state(router_token, {"cell_edge_entrypoint_ids": [str(graph_source)]}),
                BrainTraverseCellGraphConfig(scope_path="system.toon_eval", scope_match="exact", max_hops=1, limit=10),
            )
        )

    config = engram_config()
    config.engram_view = EngramViewConfig(enabled=True)
    config.cell_edges = config.cell_edges.model_copy(update={"enabled": True})
    config.security.platform_secret = "test-secret-1234"
    set_core_config(config)
    store = SqliteBrainStore(str(tmp_path / "toon-evaluation.sqlite3"), vector_dim=8)
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=(Permissions.BRAIN_READ, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE),
        allowed_tenants=("tenant-a",),
        project_binding=ProjectBound("test-project"),
        user_id="user-a",
        ttl_s=60,
    )
    source_id = await source_cell_id(store)
    source_fixture = {"source_cell_id": str(source_id)}
    adapter = official_adapter()
    try:
        async with brain_server(brain_service(store), config) as host:
            monkeypatch.setattr(get_core_config(), "brain_url", host)
            async with BrainClient(
                host=host,
                token=token,
                tenant_id="tenant-a",
                auth_backend=HmacBackend("test-project", project_secret="test-secret-1234"),
            ) as client:
                curated = await client.curate_engram(
                    engram_command(source_id, markdown="# TOON evaluation runbook\n\nOrdered second line")
                )

            for index in range(1, 5):
                results[f"engram-{index:02}"] = _json_result(
                    await brain_get_engram_executor(_state(token), BrainGetEngramConfig(engram_id=curated.engram_id))
                )
    finally:
        reset_core_config()

    scenarios = _scenarios()
    assert len(scenarios) == 12
    receipts: list[ToonEvaluationReceipt] = []
    expected_answers: dict[str, JsonValue] = {}
    paired_scenarios: list[ToolScenario] = []
    for scenario in scenarios:
        scenario_id = scenario["id"]
        tool_name = scenario["tool"]
        shape = scenario["shape"]
        path = scenario["path"]
        result = results[scenario_id]
        expected = source_fixture["source_cell_id"] if "expected_fixture" in scenario else scenario.get("expected")
        assert expected is not None
        assert _at_path(result, path) == expected
        expected_answers[scenario_id] = expected
        paired_scenarios.append(
            ToolScenario(
                scenario_id=scenario_id, tool_name=tool_name, shape=shape, result=result, expected_answer=expected
            )
        )
        receipt = evaluate_authorized_result(
            scenario_id=scenario_id, tool_name=tool_name, shape=shape, result=result, adapter=adapter
        )
        assert receipt.semantic_equal and receipt.result == "pending"
        assert json_dumps(result) not in receipt.model_dump_json()
        receipts.append(receipt)
    assert len(receipts) == 12
    gateway = _RecordingGateway(expected_answers)
    paired = evaluate_paired_scenarios(
        tuple(paired_scenarios), adapter=adapter, gateway=gateway, corpus_preflight=official_corpus_passes
    )
    assert len(gateway.calls) == 24
    assert all(receipt.result == "pass" for receipt in paired)
    assert aggregate_no_promotion(paired) is None


def test_official_toon_candidate_mutations_fail_scalar_and_row_fidelity() -> None:
    """Mutate values decoded from the real Node candidate, never a fabricated substitute."""
    official = official_adapter()
    relation_result: JsonValue = {"edges": [{"relation": "SUPPORTS", "depth": 1}], "nodes": []}
    relation_candidate = official.encode(relation_result)

    mutated_relation_text = relation_candidate.replace("SUPPORTS", "CONTRADICTS")

    def changed_relation(_: str) -> JsonValue:
        return official.decode(mutated_relation_text)

    relation_receipt = evaluate_authorized_result(
        scenario_id="graph-03",
        tool_name="brain_traverse_cell_graph",
        shape="graph",
        result=relation_result,
        adapter=ToonCandidateAdapter(encode=official.encode, decode=changed_relation),
    )
    assert relation_receipt.fallback_reason == "semantic_mismatch"

    row_result: JsonValue = {"results": [{"id": "one", "text": "requested"}, {"id": "two", "text": "kept"}]}
    row_candidate = official.encode(row_result)

    mutated_row_text = row_candidate.replace("one,requested\n", "")
    assert mutated_row_text != row_candidate

    def removed_field(_: str) -> JsonValue:
        return official.decode(mutated_row_text)

    row_receipt = evaluate_authorized_result(
        scenario_id="search-02",
        tool_name="brain_search",
        shape="search",
        result=row_result,
        adapter=ToonCandidateAdapter(encode=official.encode, decode=removed_field),
    )
    assert row_receipt.fallback_reason == "adapter_unavailable"

    specs: tuple[
        tuple[
            Literal["engram", "search", "graph"],
            Literal["brain_get_engram", "brain_search", "brain_traverse_cell_graph"],
        ],
        ...,
    ] = (
        ("engram", "brain_get_engram"),
        ("search", "brain_search"),
        ("graph", "brain_traverse_cell_graph"),
    )
    aggregate_scenarios: list[ToolScenario] = []
    aggregate_answers: dict[str, JsonValue] = {}
    for shape, tool in specs:
        for index in range(1, 5):
            scenario_id = f"{shape}-0{index}"
            aggregate_scenarios.append(
                ToolScenario(
                    scenario_id=scenario_id,
                    tool_name=tool,
                    shape=shape,
                    result={"value": index},
                    expected_answer={"ok": True},
                )
            )
            aggregate_answers[scenario_id] = {"ok": True}
    aggregate_gateway = _RecordingGateway(aggregate_answers)
    aggregate_receipts = evaluate_paired_scenarios(
        tuple(aggregate_scenarios), adapter=official, gateway=aggregate_gateway, corpus_preflight=official_corpus_passes
    )
    assert aggregate_no_promotion(aggregate_receipts) is None
    substituted = tuple(
        relation_receipt if receipt.scenario_id == "graph-03" else receipt for receipt in aggregate_receipts
    )
    assert aggregate_no_promotion(substituted) == "semantic_mismatch"
    row_substituted = tuple(
        row_receipt if receipt.scenario_id == "search-02" else receipt for receipt in aggregate_receipts
    )
    assert aggregate_no_promotion(row_substituted) == "adapter_unavailable"
