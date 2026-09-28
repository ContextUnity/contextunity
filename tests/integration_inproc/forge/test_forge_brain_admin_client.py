"""Real gRPC transport parity tests for the Forge BrainAdminClient."""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from uuid import UUID

import grpc
import pytest
from contextunity.core import brain_pb2_grpc, contextunit_pb2
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list
from contextunity.core.sdk.responses import TraceRecord
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCaseQuery

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


@dataclass(frozen=True)
class RpcEvent:
    """One decoded request received by the real gRPC server boundary."""

    rpc_name: str
    payload: ContextUnitPayload
    provenance: list[str]


class _RecordingBrainAdminServicer(brain_pb2_grpc.BrainServiceServicer):
    """Queue responses while recording calls reaching a real gRPC server."""

    def __init__(self) -> None:
        self.authorizations: list[str] = []
        self.events: list[RpcEvent] = []
        self.responses: dict[str, deque[ContextUnitPayload]] = {}

    def queue_responses(self, responses: Mapping[str, Sequence[ContextUnitPayload]]) -> None:
        """Configure response payloads consumed in request-arrival order."""
        self.responses = {rpc_name: deque(payloads) for rpc_name, payloads in responses.items()}

    def response_for(self, rpc_name: str) -> ContextUnitPayload:
        queue = self.responses.get(rpc_name)
        if queue is None or not queue:
            raise AssertionError(f"unexpected RPC {rpc_name}")
        return queue.popleft()

    def record(
        self,
        rpc_name: str,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> None:
        metadata = context.invocation_metadata()
        if metadata is None:
            raise AssertionError("gRPC request metadata is required")
        authorization = next(value for key, value in metadata if key == "authorization")
        if isinstance(authorization, bytes):
            authorization = authorization.decode()
        decoded = ContextUnit.from_protobuf(request)
        self.authorizations.append(authorization)
        self.events.append(RpcEvent(rpc_name, decoded.payload, decoded.provenance))

    async def unary(
        self,
        rpc_name: str,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Record a unary request and return its queued public payload."""
        self.record(rpc_name, request, context)
        return ContextUnit(payload=self.response_for(rpc_name)).to_protobuf(contextunit_pb2)

    async def stream(
        self,
        rpc_name: str,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Record a streaming request and yield its queued public payload."""
        self.record(rpc_name, request, context)
        yield ContextUnit(payload=self.response_for(rpc_name)).to_protobuf(contextunit_pb2)

    async def unsupported(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Fail closed for generated methods outside this client contract."""
        del request
        context.set_code(grpc.StatusCode.UNIMPLEMENTED)
        context.set_details("test servicer does not implement this method")
        return contextunit_pb2.ContextUnit()

    async def unsupported_stream(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        """Fail closed for generated streaming methods outside this client contract."""
        del request
        context.set_code(grpc.StatusCode.UNIMPLEMENTED)
        context.set_details("test servicer does not implement this method")
        yield contextunit_pb2.ContextUnit()

    AppendConversationRecord = unsupported
    ApplyConversationRetention = unsupported
    ApplyExecutionTraceRetention = unsupported
    ArchiveExecutionTraceArtifact = unsupported
    ClaimCellEmbeddingJobs = unsupported
    CreateCellEdges = unsupported
    CurateEngram = unsupported
    DeleteDocument = unsupported
    EmbedClaimedCell = unsupported
    EnqueueCellEmbedding = unsupported
    FailCellEmbeddingJob = unsupported
    FinalizeExecutionTraceArtifact = unsupported
    FinalizeEngramConsolidation = unsupported
    GetCell = unsupported
    GetCellEmbeddingStatus = unsupported
    GetEngram = unsupported
    GetEngramOperationReceipt = unsupported
    GetEngramView = unsupported
    FocusEngramView = unsupported
    ExpandEngramView = unsupported
    GetEngramViewCells = unsupported
    GetConversationHistoryStats = unsupported
    GetEmbeddingCapability = unsupported
    GetTraces = unsupported_stream
    GrantEngramSource = unsupported
    IngestDocument = unsupported
    LogTrace = unsupported
    MatchDuckDB = unsupported
    CheckEngramSourceEligibility = unsupported
    PruneExpiredBlackboard = unsupported
    PurgeExecutionTraceArtifact = unsupported
    QueryCells = unsupported_stream
    QueryEngrams = unsupported_stream
    QuerySynapses = unsupported_stream
    ReadBlackboard = unsupported
    RecordEngramOperationAttempt = unsupported
    RecordSynapse = unsupported
    ReopenDebugCase = unsupported
    ReportFaultOccurrence = unsupported
    ReportMitigationAttempt = unsupported
    ReportOutcomeObservation = unsupported
    ReportRecoveryEvidence = unsupported
    ReserveExecutionTraceArtifact = unsupported
    RetrieveContext = unsupported
    ResolveEngramsByEvidenceRefs = unsupported
    ResolveDebugCase = unsupported
    RevokeEngramSourceGrant = unsupported
    RestoreExecutionTraceArtifact = unsupported
    ReviseCellEdges = unsupported
    SearchCells = unsupported_stream
    SelectEngramSources = unsupported
    SetTenantEngramAuthority = unsupported
    TraverseCellGraph = unsupported
    UpdateSynapseQ = unsupported
    UpsertCell = unsupported
    WriteBlackboard = unsupported

    async def ProposeEngram(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        """Fail closed for the generated proposal RPC outside this admin client seam."""
        return await self.unsupported(request, context)

    async def ListTenants(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("ListTenants", request, context)

    async def AdminSearchTraces(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminSearchTraces", request, context)

    async def AdminGetTraceDetails(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetTraceDetails", request, context)

    async def AdminGetSystemAnalytics(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetSystemAnalytics", request, context)

    async def AdminGetMemoryLayerStats(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetMemoryLayerStats", request, context)

    async def AdminGetFilterOptions(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetFilterOptions", request, context)

    async def AdminGetSessionTraces(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetSessionTraces", request, context)

    async def AdminGetCells(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetCells", request, context)

    async def AdminGetAnalyticsSummary(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("AdminGetAnalyticsSummary", request, context)

    async def GetExecutionTraceArtifact(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("GetExecutionTraceArtifact", request, context)

    async def GetDebugCase(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> contextunit_pb2.ContextUnit:
        return await self.unary("GetDebugCase", request, context)

    async def QueryConversationHistory(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        async for response in self.stream("QueryConversationHistory", request, context):
            yield response

    async def QueryDebugCases(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        async for response in self.stream("QueryDebugCases", request, context):
            yield response

    async def QueryRecurringFaults(
        self,
        request: contextunit_pb2.ContextUnit,
        context: grpc.aio.ServicerContext[contextunit_pb2.ContextUnit, contextunit_pb2.ContextUnit],
    ) -> AsyncIterator[contextunit_pb2.ContextUnit]:
        async for response in self.stream("QueryRecurringFaults", request, context):
            yield response


@pytest.fixture
async def brain_admin_grpc_server() -> AsyncIterator[tuple[str, _RecordingBrainAdminServicer]]:
    """Run a generated Brain service surface over an actual grpc.aio channel."""
    servicer = _RecordingBrainAdminServicer()
    server = grpc.aio.server()
    brain_pb2_grpc.add_BrainServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}", servicer
    finally:
        await server.stop(0)


@pytest.fixture
def resolved_operator_bearer(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the bearer source used by the production client."""
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", "resolved-operator-bearer")


@pytest.mark.asyncio
async def test_list_tenants_forwards_resolved_operator_bearer_over_real_grpc(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """The public client forwards its resolved bearer over a real unary transport."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"ListTenants": [{"tenants": [{"id": "sample_project", "trace_count": 5}]}]})
    async with BrainAdminClient(host=address) as client:
        assert await client.list_tenants() == [{"id": "sample_project", "trace_count": 5}]

    assert servicer.events == [RpcEvent("ListTenants", {}, ["sdk:brain_admin_client:listtenants"])]
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"]


@pytest.mark.asyncio
async def test_admin_search_forwards_payload_and_rejects_unsupported_filters_preflight(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Unsupported filters fail before transport; valid status reaches it canonically."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    trace: TraceRecord = {
        "id": "trace-1",
        "agent_id": "agent-1",
        "terminal_status": "succeeded",
    }
    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"AdminSearchTraces": [{"traces": [trace], "total": 1}]})
    async with BrainAdminClient(host=address) as client:
        with pytest.raises(ValueError, match="service filter is unsupported"):
            await client.admin_search_traces(tenant_id="acme", service="router")
        with pytest.raises(ValueError, match="terminal Trace status"):
            await client.admin_search_traces(tenant_id="acme", status="unknown")
        with pytest.raises(ValueError, match="terminal Trace status"):
            await client.admin_search_traces(tenant_id="acme", status="")
        result = await client.admin_search_traces(
            tenant_id="sample_project",
            graph_name="support",
            user_id="operator-1",
            session_id="session-1",
            status="succeeded",
            limit=17,
            offset=23,
        )

    assert servicer.events == [
        RpcEvent(
            "AdminSearchTraces",
            {
                "tenant_id": "sample_project",
                "graph_name": "support",
                "user_id": "operator-1",
                "session_id": "session-1",
                "status": "succeeded",
                "limit": 17,
                "offset": 23,
            },
            ["sdk:brain_admin_client:adminsearchtraces"],
        )
    ]
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"]
    assert get_json_dict_list(result, "traces") == [trace]
    assert result["total"] == 1


@pytest.mark.parametrize("operator_bearer", [None, ""], ids=["missing", "empty"])
@pytest.mark.asyncio
async def test_list_tenants_without_usable_operator_bearer_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    operator_bearer: str | None,
) -> None:
    """A missing or empty bearer fails closed before a real gRPC request exists."""
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    if operator_bearer is None:
        monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    else:
        monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", operator_bearer)
    async with BrainAdminClient(host=address) as client:
        with pytest.raises(ConfigurationError, match="requires CU_FORGE_BOOTSTRAP_BEARER"):
            await client.list_tenants()

    assert servicer.events == []
    assert servicer.authorizations == []


@pytest.mark.asyncio
async def test_admin_payload_decoding_preserves_present_and_default_values(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Unary admin calls decode typed values and retain their public defaults."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    analytics: JsonDict = {
        "total_traces": 100,
        "tool_usage": {"search": 40, "write": 20},
        "traces_per_hour": [{"hour": "14:00", "count": 5}],
        "total_cost": 1.23,
    }
    address, servicer = brain_admin_grpc_server
    servicer.queue_responses(
        {
            "AdminGetFilterOptions": [
                {
                    "filter_options": {
                        "agent_ids": ["agent-1"],
                        "tenant_ids": ["sample_project"],
                        "graph_names": ["my_graph"],
                        "user_ids": ["u1"],
                    }
                },
                {},
            ],
            "AdminGetSessionTraces": [
                {
                    "traces": [
                        {"id": "t1", "session_id": "sess-1", "tenant_id": "sample_project"},
                        {"id": "t2", "session_id": "sess-1", "tenant_id": "sample_project"},
                    ]
                },
                {},
            ],
            "AdminGetCells": [
                {
                    "nodes": [
                        {
                            "id": "n1",
                            "cell_kind": "concept",
                            "title": "Test",
                            "tenant_id": "sample_project",
                        }
                    ]
                },
                {},
            ],
            "AdminGetAnalyticsSummary": [{"analytics": analytics}, {}],
        }
    )
    async with BrainAdminClient(host=address) as client:
        filter_options = await client.get_filter_options(tenant_id="sample_project")
        default_filter_options = await client.get_filter_options()
        session_traces = await client.get_session_traces("sess-1", tenant_id="sample_project")
        default_session_traces = await client.get_session_traces("sess-x")
        cells = await client.get_cells(tenant_id="sample_project", kind="concept")
        default_cells = await client.get_cells()
        summary = await client.get_analytics_summary(tenant_id="sample_project", hours=48)
        default_summary = await client.get_analytics_summary()

    assert get_json_dict({"filter_options": filter_options}, "filter_options")["agent_ids"] == ["agent-1"]
    assert default_filter_options == {}
    assert as_json_dict_list(session_traces)[0]["id"] == "t1"
    assert default_session_traces == []
    assert as_json_dict(cells[0])["id"] == "n1"
    assert default_cells == []
    assert summary["total_traces"] == 100
    assert get_json_dict(summary, "tool_usage")["search"] == 40
    assert get_json_dict_list(summary, "traces_per_hour")[0]["hour"] == "14:00"
    assert summary["total_cost"] == 1.23
    assert default_summary == {}
    assert [event.payload for event in servicer.events] == [
        {"tenant_id": "sample_project"},
        {},
        {"session_id": "sess-1", "tenant_id": "sample_project"},
        {"session_id": "sess-x"},
        {"limit": 50, "tenant_id": "sample_project", "kind": "concept"},
        {"limit": 50},
        {"tenant_id": "sample_project", "hours": 48},
        {},
    ]


@pytest.mark.asyncio
async def test_admin_detail_analytics_memory_and_artifact_reads_use_generated_service_surface(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """All remaining public unary reads preserve payloads and empty-result defaults."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    trace_response: ContextUnitPayload = {
        "trace": {"id": "trace-1", "tenant_id": "sample_project", "status": "succeeded"}
    }
    analytics_response: ContextUnitPayload = {"analytics": {"total_traces": 4, "period_hours": 24}}
    layer_stats_response: ContextUnitPayload = {"layer_stats": {"conversation_records": {"count": 3}}}
    artifact: ContextUnitPayload = {
        "artifact_id": "artifact-1",
        "content": "redacted trace payload",
        "content_type": "application/json",
    }
    address, servicer = brain_admin_grpc_server
    responses: dict[str, Sequence[ContextUnitPayload]] = {
        "AdminGetTraceDetails": [trace_response, {}],
        "AdminGetSystemAnalytics": [analytics_response, {}],
        "AdminGetMemoryLayerStats": [layer_stats_response, {}],
        "GetExecutionTraceArtifact": [artifact],
    }
    servicer.queue_responses(responses)
    async with BrainAdminClient(host=address) as client:
        trace_detail = await client.admin_get_trace_details("trace-1", tenant_id="sample_project")
        missing_trace_detail = await client.admin_get_trace_details("missing-trace")
        system_analytics = await client.admin_get_system_analytics(tenant_id="sample_project", hours=24)
        default_system_analytics = await client.admin_get_system_analytics()
        memory_stats = await client.admin_get_memory_layer_stats(
            tenant_id="sample_project", layer="conversation_records"
        )
        default_memory_stats = await client.admin_get_memory_layer_stats()
        trace_artifact = await client.get_execution_trace_artifact(
            tenant_id="sample_project",
            project_id="project-1",
            user_id="operator-1",
            artifact_id="artifact-1",
        )

    assert trace_detail == get_json_dict(trace_response, "trace")
    assert missing_trace_detail is None
    assert system_analytics == get_json_dict(analytics_response, "analytics")
    assert default_system_analytics == {}
    assert memory_stats == get_json_dict(layer_stats_response, "layer_stats")
    assert default_memory_stats == {}
    assert trace_artifact == artifact
    assert [event.payload for event in servicer.events] == [
        {"trace_id": "trace-1", "tenant_id": "sample_project"},
        {"trace_id": "missing-trace"},
        {"tenant_id": "sample_project", "hours": 24},
        {},
        {"tenant_id": "sample_project", "layer": "conversation_records"},
        {},
        {
            "tenant_id": "sample_project",
            "project_id": "project-1",
            "user_id": "operator-1",
            "artifact_id": "artifact-1",
        },
    ]
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"] * 7


@pytest.mark.asyncio
async def test_query_conversation_history_streams_strict_canonical_records(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Conversation history uses a real server stream and canonical record decoding."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    record: ContextUnitPayload = {
        "record_id": "11111111-1111-4111-8111-111111111111",
        "tenant_id": "sample_project",
        "user_id": "u1",
        "session_id": None,
        "role": "user",
        "kind": "message",
        "content": "hello",
        "content_hash": "sha256:" + "a" * 64,
        "source_hash": "sha256:" + "b" * 64,
        "graph_run_id": None,
        "created_at": "2026-01-01T00:00:00Z",
        "metadata_version": 1,
        "idempotency_key": "test:1",
        "metadata": {},
    }
    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"QueryConversationHistory": [record]})
    async with BrainAdminClient(host=address) as client:
        result = await client.query_conversation_history(tenant_id="sample_project", projection="recent", user_id="u1")

    assert get_json_dict_list({"records": result}, "records")[0]["record_id"] == record["record_id"]
    assert servicer.events == [
        RpcEvent(
            "QueryConversationHistory",
            {
                "tenant_id": "sample_project",
                "projection": "recent",
                "limit": 100,
                "offset": 0,
                "user_id": "u1",
            },
            ["sdk:brain_admin_client:queryconversationhistory"],
        )
    ]


def _debug_case_payload(*, case_id: str) -> ContextUnitPayload:
    """Return one valid DebugCase wire payload for typed client decoding."""
    return {
        "case_id": case_id,
        "tenant_id": "acme",
        "fingerprint_version": "contextunity.udb-fingerprint/v1",
        "fingerprint": "a" * 64,
        "fault_class": "upstream_fault",
        "operation_kind": "brain_search",
        "policy_version": "contextunity.error-evidence/v1",
        "comparison_key": {
            "tenant_id": "acme",
            "operation_kind": "brain_search",
            "subject_ref": "brain:search",
            "effect_ref": None,
            "capability_class": "brain:search",
        },
        "state": "open",
        "fault_count": 2,
        "success_count": 1,
        "q_error": 0.6,
        "case_revision": 3,
        "first_occurred_at": "2026-07-16T12:00:00Z",
        "last_occurred_at": "2026-07-16T12:01:00Z",
        "resolved_at": None,
    }


@pytest.mark.asyncio
async def test_debug_case_calls_stream_typed_models_and_default_history(
    brain_admin_grpc_server: tuple[str, _RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Debug reads preserve typed decoding, streaming, and default history bounds."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    case_id = "11111111-1111-4111-8111-111111111111"
    trace_id = UUID("22222222-2222-4222-8222-222222222222")
    case = _debug_case_payload(case_id=case_id)
    detail: ContextUnitPayload = {
        "case": case,
        "occurrences": [
            {
                "occurrence_id": "33333333-3333-4333-8333-333333333333",
                "fault_code": "brain.search.unavailable",
                "trace_id": str(trace_id),
                "graph_run_id": None,
                "node_id": None,
                "step_id": None,
                "occurred_at": "2026-07-16T12:00:00Z",
            }
        ],
        "mitigations": [],
        "recoveries": [],
        "transitions": [],
    }
    address, servicer = brain_admin_grpc_server
    servicer.queue_responses(
        {
            "GetDebugCase": [{"case": case}, {"detail": detail}, {"detail": detail}],
            "QueryDebugCases": [{"case": case}],
            "QueryRecurringFaults": [{"case": case}],
        }
    )
    query = DebugCaseQuery(trace_id=trace_id, limit=5)
    async with BrainAdminClient(host=address) as client:
        fetched_case = await client.get_debug_case(tenant_id="acme", case_id=case_id)
        cases = await client.query_debug_cases(tenant_id="acme", query=query)
        recurring = await client.query_recurring_faults(tenant_id="acme", query=query)
        default_detail = await client.get_debug_case_detail(tenant_id="acme", case_id=case_id)
        override_detail = await client.get_debug_case_detail(tenant_id="acme", case_id=case_id, history_limit=7)

    assert fetched_case.tenant_id == "acme"
    assert fetched_case.fault_count == 2
    assert cases[0].case_id == recurring[0].case_id
    assert default_detail.occurrences[0].trace_id == trace_id
    assert override_detail.occurrences[0].trace_id == trace_id
    assert [event.payload for event in servicer.events] == [
        {"tenant_id": "acme", "case_id": case_id},
        {
            "tenant_id": "acme",
            "query": {
                "state": None,
                "minimum_fault_count": 1,
                "trace_id": "22222222-2222-4222-8222-222222222222",
                "graph_run_id": None,
                "limit": 5,
            },
        },
        {
            "tenant_id": "acme",
            "query": {
                "state": None,
                "minimum_fault_count": 1,
                "trace_id": "22222222-2222-4222-8222-222222222222",
                "graph_run_id": None,
                "limit": 5,
            },
        },
        {"tenant_id": "acme", "case_id": case_id, "include_history": True, "history_limit": 20},
        {"tenant_id": "acme", "case_id": case_id, "include_history": True, "history_limit": 7},
    ]
