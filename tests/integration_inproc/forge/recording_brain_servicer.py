"""Recording Brain servicer behind the Forge BrainAdminClient suites.

RPCs outside the client contract answer UNIMPLEMENTED.
"""

from __future__ import annotations

from collections import deque
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass

import grpc
from contextunity.core import brain_pb2_grpc, contextunit_pb2
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.types import ContextUnitPayload


@dataclass(frozen=True)
class RpcEvent:
    """One decoded request received by the real gRPC server boundary."""

    rpc_name: str
    payload: ContextUnitPayload
    provenance: list[str]


class RecordingBrainAdminServicer(brain_pb2_grpc.BrainServiceServicer):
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
