"""Selected public SDK serialization contracts through real generated stubs."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Literal
from uuid import UUID

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.consolidation import ConsolidationRequest
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.clients import router as router_module
from contextunity.core.sdk.clients.shield import ShieldClient as ShieldClientImpl
from contextunity.core.sdk.clients.worker import WorkerClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.responses import is_result_event
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.sdk.tools import FunctionTool, ToolRegistry
from contextunity.core.search_cells import SearchScope
from contextunity.core.types import ContextUnitPayload, is_json_dict
from google.protobuf.json_format import MessageToDict

ClientKind = Literal["brain", "router", "shield", "worker"]


def _bearer() -> str:
    return "test-token"


def _as_payload(value: object) -> dict[str, object]:
    if not is_json_dict(value):
        raise TypeError("expected JSON object payload")
    return dict(value)


def _request_payload(req: contextunit_pb2.ContextUnit) -> dict[str, object]:
    return _as_payload(MessageToDict(req.payload))


def _unit(payload: dict[str, object]) -> contextunit_pb2.ContextUnit:
    return ContextUnit(payload=payload).to_protobuf(contextunit_pb2)


def _offset(payload: dict[str, object]) -> int:
    raw = payload.get("offset", 0)
    if isinstance(raw, bool):
        return 0
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float):
        return int(raw)
    return 0


@dataclass
class _RpcTrace:
    by_rpc: dict[str, dict[str, object]] = field(default_factory=dict)
    provenance_by_rpc: dict[str, list[str]] = field(default_factory=dict)
    offsets: list[int] = field(default_factory=list)


class _UnaryRpc:
    def __init__(self, transport: _ExternalTransport, rpc: str) -> None:
        self.transport = transport
        self.rpc = rpc

    async def __call__(
        self,
        req: contextunit_pb2.ContextUnit,
        metadata: object = None,
    ) -> contextunit_pb2.ContextUnit:
        _ = metadata
        self.transport.record(self.rpc, req)
        return _unit(dict(self.transport.unary[self.rpc]))


class _StreamingRpc:
    def __init__(self, transport: _ExternalTransport, rpc: str) -> None:
        self.transport = transport
        self.rpc = rpc

    async def __call__(
        self,
        req: contextunit_pb2.ContextUnit,
        metadata: object = None,
        timeout: object = None,
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        _ = (metadata, timeout)
        payload = self.transport.record(self.rpc, req)
        if self.rpc == "QueryCells":
            offset = _offset(payload)
            self.transport.trace.offsets.append(offset)
            if self.transport.query_cells_mode == "budget":
                yield _unit({"id": "cell-0", "content": "oversized"})
                return
            count = 2 if offset < 4 else 1
            for index in range(count):
                yield _unit({"id": f"cell-{offset + index}", "content_hash": "sha256:value"})
            return
        for item in self.transport.streams.get(self.rpc, []):
            yield _unit(dict(item))


class _ExternalTransport:
    """Typed external transport used by the real generated service stubs."""

    def __init__(
        self,
        *,
        trace: _RpcTrace,
        unary: dict[str, ContextUnitPayload] | None = None,
        streams: dict[str, list[ContextUnitPayload]] | None = None,
        query_cells_mode: str = "pages",
    ) -> None:
        self.trace = trace
        self.unary = unary or {}
        self.streams = streams or {}
        self.query_cells_mode = query_cells_mode

    def record(self, rpc: str, req: contextunit_pb2.ContextUnit) -> dict[str, object]:
        payload = _request_payload(req)
        self.trace.by_rpc[rpc] = payload
        self.trace.provenance_by_rpc[rpc] = list(req.provenance)
        return payload

    def unary_unary(self, method: str, *args: object, **kwargs: object) -> _UnaryRpc:
        _ = (args, kwargs)
        return _UnaryRpc(self, method.rsplit("/", maxsplit=1)[-1])

    def unary_stream(self, method: str, *args: object, **kwargs: object) -> _StreamingRpc:
        _ = (args, kwargs)
        return _StreamingRpc(self, method.rsplit("/", maxsplit=1)[-1])

    def stream_stream(self, method: str, *args: object, **kwargs: object) -> _StreamingRpc:
        _ = (args, kwargs)
        return _StreamingRpc(self, method.rsplit("/", maxsplit=1)[-1])

    async def close(self) -> None:
        return None


def _connect(
    monkeypatch: pytest.MonkeyPatch,
    client_cls: type[BrainClient] | type[router_module.RouterClient] | type[ShieldClientImpl] | type[WorkerClient],
    *,
    unary: dict[str, ContextUnitPayload] | None = None,
    streams: dict[str, list[ContextUnitPayload]] | None = None,
    query_cells_mode: str = "pages",
) -> tuple[BrainClient | router_module.RouterClient | ShieldClientImpl | WorkerClient, _RpcTrace]:
    trace = _RpcTrace()

    def create_channel(
        target: str,
        config: object | None = None,
        *,
        tls_server_name_override: str | None = None,
    ) -> _ExternalTransport:
        _ = (target, config, tls_server_name_override)
        return _ExternalTransport(
            trace=trace,
            unary=unary,
            streams=streams,
            query_cells_mode=query_cells_mode,
        )

    monkeypatch.setattr("contextunity.core.grpc_utils.create_channel", create_channel)
    client = client_cls(host="localhost:9", token=_bearer)
    return client, trace


@dataclass(frozen=True)
class _UnaryCase:
    case_id: str
    kind: ClientKind
    rpc: str
    unary: dict[str, ContextUnitPayload]
    expected_request: dict[str, object]


_UNARY_CASES = (
    _UnaryCase(
        case_id="MatchDuckDB",
        kind="brain",
        rpc="MatchDuckDB",
        unary={"MatchDuckDB": {"duckdb_matches": [{"id": "a"}], "duckdb_leftovers_count": 2}},
        expected_request={
            "tenant_id": "tenant-a",
            "unmatched_url": "https://example.test/unmatched.parquet",
            "canonical_url": "https://example.test/canonical.parquet",
            "leftovers_put_url": "https://example.test/leftovers.json",
        },
    ),
    _UnaryCase(
        case_id="ApplyExecutionTraceRetention",
        kind="brain",
        rpc="ApplyExecutionTraceRetention",
        unary={"ApplyExecutionTraceRetention": {"deleted_count": 3}},
        expected_request={"tenant_id": "tenant-a", "older_than_days": 45.0},
    ),
    _UnaryCase(
        case_id="Scan",
        kind="shield",
        rpc="Scan",
        unary={
            "Scan": {
                "allowed": True,
                "blocked": False,
                "reason": "",
                "severity": "LOW",
                "latency_ms": 1.5,
                "threats": [],
            }
        },
        expected_request={"text": "hello"},
    ),
    _UnaryCase(
        case_id="ExecuteAgent",
        kind="router",
        rpc="ExecuteAgent",
        unary={
            "ExecuteAgent": {
                "response": "done",
                "session_id": "sess-1",
                "metadata": {"transport": "disabled"},
                "match_stats": {"matched": 3},
                "matches": [{"id": "a"}],
            }
        },
        expected_request={"agent_id": "project:test:agent"},
    ),
    _UnaryCase(
        case_id="ExecuteNode",
        kind="router",
        rpc="ExecuteNode",
        unary={
            "ExecuteNode": {
                "output": {"result": [{"id": "a"}]},
                "node_name": "callback_node",
                "execution_ms": 42,
                "custom_metric": 99,
            }
        },
        expected_request={
            "graph_name": "project:test:callback_graph",
            "node_name": "callback_node",
            "state": {"value": 1.0},
        },
    ),
    _UnaryCase(
        case_id="GetTaskStatus",
        kind="worker",
        rpc="GetTaskStatus",
        unary={"GetTaskStatus": {"status": "running"}},
        expected_request={"workflow_id": "wf-123"},
    ),
)


def _client_cls(
    kind: ClientKind,
) -> type[BrainClient] | type[router_module.RouterClient] | type[ShieldClientImpl] | type[WorkerClient]:
    if kind == "brain":
        return BrainClient
    if kind == "router":
        return router_module.RouterClient
    if kind == "shield":
        return ShieldClientImpl
    return WorkerClient


async def _invoke_unary(
    kind: ClientKind,
    rpc: str,
    client: BrainClient | router_module.RouterClient | ShieldClientImpl | WorkerClient,
) -> object:
    if kind == "brain" and rpc == "MatchDuckDB":
        assert isinstance(client, BrainClient)
        return await client.match_duckdb(
            tenant_id="tenant-a",
            unmatched_url="https://example.test/unmatched.parquet",
            canonical_url="https://example.test/canonical.parquet",
            leftovers_put_url="https://example.test/leftovers.json",
        )
    if kind == "brain" and rpc == "ApplyExecutionTraceRetention":
        assert isinstance(client, BrainClient)
        return await client.apply_execution_trace_retention(tenant_id="tenant-a", older_than_days=45)
    if kind == "shield" and rpc == "Scan":
        assert isinstance(client, ShieldClientImpl)
        return await client.scan(content="hello")
    if kind == "router" and rpc == "ExecuteAgent":
        assert isinstance(client, router_module.RouterClient)
        return await client.execute_agent(
            "project:test:agent",
            {"intent": "match"},
            metadata={"transport": "test"},
        )
    if kind == "router" and rpc == "ExecuteNode":
        assert isinstance(client, router_module.RouterClient)
        return await client.execute_node(
            graph_name="project:test:callback_graph",
            node_name="callback_node",
            state={"value": 1},
        )
    if kind == "worker" and rpc == "GetTaskStatus":
        assert isinstance(client, WorkerClient)
        return await client.get_task_status("wf-123")
    raise AssertionError(f"unhandled RPC {kind}.{rpc}")


def _assert_unary_result(rpc: str, result: object) -> None:
    if rpc == "MatchDuckDB":
        assert isinstance(result, dict)
        assert result["duckdb_leftovers_count"] == 2
        return
    if rpc == "ApplyExecutionTraceRetention":
        assert result == 3
        return
    if rpc == "Scan":
        payload = _as_payload(result)
        assert payload["allowed"] is True
        assert payload["blocked"] is False
        assert "passed" not in payload
        assert "violations" not in payload
        return
    if rpc == "ExecuteAgent":
        payload = _as_payload(result)
        assert payload["response"] == "done"
        assert payload["session_id"] == "sess-1"
        assert payload["metadata"] == {"transport": "disabled"}
        assert payload["match_stats"] == {"matched": 3}
        assert payload["matches"] == [{"id": "a"}]
        return
    if rpc == "ExecuteNode":
        payload = _as_payload(result)
        assert payload["node_name"] == "callback_node"
        assert payload["output"] == {"result": [{"id": "a"}]}
        assert payload["execution_ms"] == 42
        assert payload["custom_metric"] == 99
        return
    if rpc == "GetTaskStatus":
        payload = _as_payload(result)
        assert payload["status"] == "running"
        return
    raise AssertionError(f"unhandled result check {rpc}")


@pytest.mark.asyncio
@pytest.mark.parametrize("case", _UNARY_CASES, ids=lambda case: case.case_id)
async def test_selected_sdk_unary_serialization_contracts(monkeypatch: pytest.MonkeyPatch, case: _UnaryCase) -> None:
    client, trace = _connect(monkeypatch, _client_cls(case.kind), unary=case.unary)
    result = await _invoke_unary(case.kind, case.rpc, client)
    captured = trace.by_rpc[case.rpc]
    for key, value in case.expected_request.items():
        assert captured[key] == value
    if case.rpc == "ExecuteAgent":
        graph_input = captured.get("input")
        assert is_json_dict(graph_input)
        assert graph_input["intent"] == "match"
        merged_meta = graph_input.get("metadata")
        assert is_json_dict(merged_meta)
        assert merged_meta["transport"] == "test"
    if case.rpc == "ExecuteNode":
        assert "tenant_id" not in captured
    if case.rpc == "GetTaskStatus":
        assert captured == {"workflow_id": "wf-123"}
    _assert_unary_result(case.rpc, result)


@pytest.mark.asyncio
async def test_brain_client_query_conversation_history_returns_strict_records(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record: ContextUnitPayload = {
        "record_id": "11111111-1111-4111-8111-111111111111",
        "tenant_id": "tenant-a",
        "user_id": "user-1",
        "session_id": "session-a",
        "role": "assistant",
        "kind": "turn_summary",
        "content": "old conversation",
        "content_hash": "sha256:" + "a" * 64,
        "source_hash": "sha256:" + "b" * 64,
        "graph_run_id": "22222222-2222-4222-8222-222222222222",
        "created_at": "2026-01-01T00:00:00Z",
        "metadata_version": 1,
        "idempotency_key": "worker:summary:1",
        "metadata": {"synapse_ids": ["syn-1"]},
    }
    client, _trace = _connect(
        monkeypatch,
        BrainClient,
        streams={"QueryConversationHistory": [record]},
    )
    assert isinstance(client, BrainClient)
    records = await client.query_conversation_history(
        tenant_id="tenant-a",
        projection="session",
        session_id="session-a",
        user_id="user-1",
        limit=10,
    )
    assert records[0].record_id == UUID("11111111-1111-4111-8111-111111111111")
    assert records[0].source_hash == "sha256:" + "b" * 64
    assert _trace.by_rpc["QueryConversationHistory"]["session_id"] == "session-a"
    assert _trace.by_rpc["QueryConversationHistory"]["user_id"] == "user-1"


@pytest.mark.asyncio
async def test_brain_client_search_cells_encodes_provenance_and_decodes_stream(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    streams: dict[str, list[ContextUnitPayload]] = {
        "SearchCells": [
            {
                "kind": "cell",
                "cell": {
                    "id": "cell-1",
                    "tenant_id": "tenant-a",
                    "cell_kind": "documentation",
                    "content": "bounded content",
                    "score": 0.8,
                    "source_type": "docs",
                    "scope_path": "system.blueprints",
                    "metadata": {},
                },
            },
            {
                "kind": "summary",
                "summary": {
                    "decision": "applied",
                    "effective_scope": {
                        "mode": "descendants",
                        "path": "system.blueprints",
                        "max_depth": 3,
                    },
                },
            },
        ]
    }
    client, trace = _connect(monkeypatch, BrainClient, streams=streams)
    assert isinstance(client, BrainClient)

    result = await client.search_cells(
        tenant_id="tenant-a",
        query_text="blueprint",
        scope=SearchScope(mode="descendants", path="system.blueprints", max_depth=3),
        cell_kinds=("documentation",),
        source_types=("docs",),
        limit=1,
    )

    assert trace.by_rpc["SearchCells"] == {
        "tenant_id": "tenant-a",
        "query_text": "blueprint",
        "scope": {"mode": "descendants", "path": "system.blueprints", "max_depth": 3.0},
        "cell_kinds": ["documentation"],
        "source_types": ["docs"],
        "metadata_filter": {},
        "limit": 1.0,
        "retrieval_strategy": "semantic",
    }
    assert trace.provenance_by_rpc["SearchCells"] == ["sdk:brain_client:search_cells"]
    assert tuple(cell.id for cell in result.require_applied()) == ("cell-1",)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ("pages", "budget"))
async def test_brain_client_query_all_cells(monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    client, trace = _connect(monkeypatch, BrainClient, query_cells_mode=mode)
    assert isinstance(client, BrainClient)
    if mode == "budget":
        with pytest.raises(ValueError, match="response byte budget"):
            await client.query_all_cells(tenant_id="tenant-a", page_size=1, max_items=1, max_response_bytes=8)
        return
    cells = await client.query_all_cells(tenant_id="tenant-a", page_size=2, max_items=10)
    assert trace.offsets == [0, 2, 4]
    assert [cell["id"] for cell in cells] == ["cell-0", "cell-1", "cell-2", "cell-3", "cell-4"]


@pytest.mark.asyncio
async def test_shield_secret_methods_preserve_explicit_tenant_id(monkeypatch: pytest.MonkeyPatch) -> None:
    unary: dict[str, ContextUnitPayload] = {
        "GetSecret": {"rpc": "GetSecret"},
        "PutSecret": {"rpc": "PutSecret"},
        "ListSecrets": {"rpc": "ListSecrets"},
        "RotateSecret": {"rpc": "RotateSecret"},
    }
    client, trace = _connect(monkeypatch, ShieldClientImpl, unary=unary)
    assert isinstance(client, ShieldClientImpl)
    await client.get_secret(path="db/password", tenant_id="tenant-b")
    captured = [dict(trace.by_rpc["GetSecret"])]
    await client.put_secret(
        path="db/password",
        value="secret",
        tags={"scope": "db"},
        tenant_id="tenant-b",
    )
    captured.append(dict(trace.by_rpc["PutSecret"]))
    await client.list_secrets(prefix="db/", tenant_id="tenant-b")
    captured.append(dict(trace.by_rpc["ListSecrets"]))
    await client.rotate_secret(path="db/password", new_value="new", tenant_id="tenant-b")
    captured.append(dict(trace.by_rpc["RotateSecret"]))
    assert [payload["tenant_id"] for payload in captured] == [
        "tenant-b",
        "tenant-b",
        "tenant-b",
        "tenant-b",
    ]
    assert captured[1]["tags"] == {"scope": "db"}


@pytest.mark.asyncio
async def test_router_fault_spool_sdk_uses_only_sanitized_operator_projections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    record_id = "00000000-0000-0000-0000-000000000001"
    status: ContextUnitPayload = {
        "pending_count": 1,
        "replayed_count": 0,
        "poison_count": 0,
        "discarded_by_policy_count": 0,
        "oldest_pending_age_seconds": 4,
        "capacity_state": "available",
        "last_error_code": "udb.delivery_failed",
    }
    record: ContextUnitPayload = {
        "record_id": record_id,
        "delivery_kind": "occurrence",
        "state": "pending",
        "attempt_count": 1,
        "next_attempt_at": "2026-07-17T00:00:00Z",
        "last_error_code": "udb.delivery_failed",
    }
    discarded_record = dict(record)
    discarded_record["state"] = "discarded_by_policy"
    replay_status = dict(status)
    replay_status["pending_count"] = 0
    replay_status["replayed_count"] = 1
    unary: dict[str, ContextUnitPayload] = {
        "GetFaultSpoolStatus": {"fault_spool": {"enabled": True, "status": status}},
        "ListFaultSpoolRecords": {"records": [record]},
        "ReplayFaultSpool": {
            "batch": {
                "lease_acquired": True,
                "claimed_count": 1,
                "outcomes": [{"record_id": record_id, "state": "replayed"}],
                "status": replay_status,
            }
        },
        "DiscardFaultSpoolRecord": {"record": discarded_record},
        "PurgeFaultSpoolTerminalRecords": {
            "purge": {
                "purge_id": "00000000-0000-0000-0000-000000000002",
                "actor_id": "operator:alice",
                "purged_count": 1,
                "retention_seconds": 604800,
                "purged_at": "2026-07-17T00:00:00Z",
            }
        },
    }
    client, trace = _connect(monkeypatch, router_module.RouterClient, unary=unary)
    assert isinstance(client, router_module.RouterClient)
    operator_status = await client.get_fault_spool_status()
    records = await client.list_fault_spool_records()
    batch = await client.replay_fault_spool()
    discarded = await client.discard_fault_spool_record(
        record_id=UUID(record_id),
        disposition_id="operator:discard:1",
        reason_code="operator.not_replayable",
    )
    purged = await client.purge_fault_spool_terminal_records()
    assert operator_status.enabled is True
    assert operator_status.status is not None
    assert operator_status.status.pending_count == 1
    assert records[0].record_id == UUID(record_id)
    assert batch.outcomes[0].state == "replayed"
    assert discarded.state == "discarded_by_policy"
    assert purged.actor_id == "operator:alice"
    assert purged.purged_count == 1
    assert trace.by_rpc["DiscardFaultSpoolRecord"] == {
        "record_id": record_id,
        "disposition_id": "operator:discard:1",
        "reason_code": "operator.not_replayable",
    }
    assert trace.by_rpc["PurgeFaultSpoolTerminalRecords"] == {}


@pytest.mark.asyncio
async def test_router_stream_agent_yields_brain_events(monkeypatch: pytest.MonkeyPatch) -> None:
    client, _trace = _connect(
        monkeypatch,
        router_module.RouterClient,
        streams={"StreamAgent": [{"event_type": "brain_event", "event": {"type": "node_start"}}]},
    )
    assert isinstance(client, router_module.RouterClient)
    events = [item async for item in client.stream_agent(graph_name="graph-a", payload={"value": 1})]
    assert len(events) == 1
    event_type, event_data, metrics = events[0]
    assert event_type == "brain_event"
    assert event_data["event_type"] == "brain_event"
    assert event_data["event"] == {"type": "node_start"}
    assert metrics is not None


@pytest.mark.asyncio
async def test_consolidation_sdk_uses_only_the_two_public_brain_rpcs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public client serializes the closed request and performs no hidden action."""
    operation_id = UUID("33333333-3333-4333-8333-333333333333")
    run_id = UUID("44444444-4444-4444-8444-444444444444")
    request = ConsolidationRequest.model_validate(
        {
            "operation_id": operation_id,
            "scope": {"mode": "tenant"},
        }
    )
    run: ContextUnitPayload = {
        "run_id": str(run_id),
        "operation_id": str(operation_id),
        "request_digest": request.canonical_digest(),
        "status": "gate_off",
        "scope": {"mode": "tenant"},
        "reason": "brain_gate_off",
    }
    client, trace = _connect(
        monkeypatch,
        BrainClient,
        unary={
            "StartConsolidation": run,
            "GetConsolidationRun": {"run": run, "next_action": "none"},
        },
    )
    assert isinstance(client, BrainClient)

    started = await client.start_consolidation(request)
    explanation = await client.get_consolidation_run(run_id)

    assert started.run_id == run_id
    assert explanation is not None
    assert explanation.run == started
    assert trace.by_rpc["StartConsolidation"] == request.model_dump(mode="json")
    assert trace.provenance_by_rpc["StartConsolidation"] == ["sdk:brain_client:start_consolidation"]
    assert trace.by_rpc["GetConsolidationRun"] == {"run_id": str(run_id)}
    assert trace.provenance_by_rpc["GetConsolidationRun"] == ["sdk:brain_client:get_consolidation_run"]
    assert set(trace.by_rpc) == {"StartConsolidation", "GetConsolidationRun"}


@pytest.mark.asyncio
async def test_worker_client_serializes_a_typed_stable_workflow_identity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SDK emits the owner UUID as a ContextUnit payload string."""
    identity = UUID("55555555-5555-4555-8555-555555555555")
    client, trace = _connect(
        monkeypatch,
        WorkerClient,
        unary={"StartWorkflow": {"status": "started"}},
    )
    assert isinstance(client, WorkerClient)

    result = await client.start_workflow(
        workflow_type="ConsolidationWorkflow",
        args=[],
        workflow_identity=identity,
    )

    assert result == {"status": "started"}
    assert trace.by_rpc["StartWorkflow"] == {
        "workflow_type": "ConsolidationWorkflow",
        "args": [],
        "workflow_identity": str(identity),
    }
    assert trace.provenance_by_rpc["StartWorkflow"] == ["sdk:worker_client:StartWorkflow"]


def test_stream_guards_narrow_open_result_payload() -> None:
    payload: ContextUnitPayload = {"event_type": "result", "matches": [{"id": "a"}]}
    assert is_result_event(payload)
    if is_result_event(payload):
        assert payload.get("matches") == [{"id": "a"}]


@pytest.mark.asyncio
async def test_public_toolkit_registry_bidi_composition() -> None:
    ToolRegistry.clear()

    class ContractToolkit(FederatedToolkit):
        @tool()
        async def summarize(self, value: int) -> dict[str, object]:
            ctx = self.ctx
            assert ctx is not None
            return {"value": value, "tenant": ctx.caller_tenant}

    try:
        definition = ContractToolkit.discover_tools()["summarize"]
        ToolRegistry.register(FunctionTool(definition.name, definition.fn))
        assert ToolRegistry.build_handler() is not None
        result = await ToolRegistry.execute(
            "summarize",
            {"value": 7},
            FederatedToolCallContext(
                project_id="proj",
                tool_name="summarize",
                request_id="req-1",
                caller_tenant="tenant-a",
            ),
        )
        assert result == {"value": 7, "tenant": "tenant-a"}
    finally:
        ToolRegistry.clear()


pytestmark = pytest.mark.unit
