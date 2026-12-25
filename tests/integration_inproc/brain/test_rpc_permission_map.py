"""Generated Brain descriptor coverage of the production RPC permission map."""

from __future__ import annotations

import pytest
from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP
from contextunity.core import brain_pb2
from contextunity.core.permissions import Permissions

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_EXPECTED_DESCRIPTOR_PERMISSIONS: dict[str, str] = {
    "SearchCells": Permissions.BRAIN_READ,
    "CreateCellEdges": Permissions.BRAIN_WRITE,
    "ReviseCellEdges": Permissions.BRAIN_WRITE,
    "TraverseCellGraph": Permissions.BRAIN_READ,
    "IngestDocument": Permissions.BRAIN_WRITE,
    "UpsertCell": Permissions.BRAIN_WRITE,
    "QueryCells": Permissions.BRAIN_READ,
    "RetrieveContext": Permissions.BRAIN_READ,
    "GetCell": Permissions.BRAIN_READ,
    "DeleteDocument": Permissions.BRAIN_WRITE,
    "ProposeEngram": Permissions.BRAIN_WRITE,
    "CurateEngram": Permissions.BRAIN_WRITE,
    "GetEngram": Permissions.BRAIN_READ,
    "ResolveEngramsByEvidenceRefs": Permissions.BRAIN_READ,
    "GrantEngramSource": Permissions.BRAIN_WRITE,
    "RevokeEngramSourceGrant": Permissions.BRAIN_WRITE,
    "SetTenantEngramAuthority": Permissions.BRAIN_WRITE,
    "SelectEngramSources": "brain:engram:consolidate",
    "CheckEngramSourceEligibility": "brain:engram:consolidate",
    "RecordEngramOperationAttempt": "brain:engram:consolidate",
    "GetEngramOperationReceipt": "brain:engram:consolidate",
    "FinalizeEngramConsolidation": "brain:engram:consolidate",
    "GetEngramView": Permissions.BRAIN_READ,
    "FocusEngramView": Permissions.BRAIN_READ,
    "ExpandEngramView": Permissions.BRAIN_READ,
    "GetEngramViewCells": Permissions.BRAIN_READ,
    "QueryEngrams": Permissions.BRAIN_READ,
    "EnqueueCellEmbedding": Permissions.BRAIN_WRITE,
    "ClaimCellEmbeddingJobs": Permissions.BRAIN_EMBED,
    "EmbedClaimedCell": Permissions.BRAIN_EMBED,
    "FailCellEmbeddingJob": Permissions.BRAIN_EMBED,
    "GetCellEmbeddingStatus": Permissions.BRAIN_READ,
    "GetEmbeddingCapability": Permissions.BRAIN_READ,
    "AppendConversationRecord": Permissions.MEMORY_WRITE,
    "QueryConversationHistory": Permissions.CONVERSATION_READ,
    "GetConversationHistoryStats": Permissions.CONVERSATION_READ,
    "ApplyConversationRetention": Permissions.MEMORY_WRITE,
    "ApplyExecutionTraceRetention": Permissions.TRACE_WRITE,
    "WriteBlackboard": Permissions.MEMORY_WRITE,
    "ReadBlackboard": Permissions.MEMORY_READ,
    "PruneExpiredBlackboard": Permissions.MEMORY_WRITE,
    "RecordSynapse": Permissions.MEMORY_WRITE,
    "QuerySynapses": Permissions.MEMORY_READ,
    "UpdateSynapseQ": Permissions.MEMORY_WRITE,
    "ReportOutcomeObservation": Permissions.ADMIN_WRITE,
    "LogTrace": Permissions.TRACE_WRITE,
    "GetTraces": Permissions.TRACE_READ,
    "ReserveExecutionTraceArtifact": Permissions.TRACE_WRITE,
    "FinalizeExecutionTraceArtifact": Permissions.TRACE_WRITE,
    "GetExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_READ,
    "ArchiveExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "RestoreExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "PurgeExecutionTraceArtifact": Permissions.TRACE_ARTIFACT_LIFECYCLE,
    "ReportFaultOccurrence": Permissions.TRACE_WRITE,
    "ReportMitigationAttempt": Permissions.TRACE_WRITE,
    "ReportRecoveryEvidence": Permissions.TRACE_WRITE,
    "ResolveDebugCase": Permissions.TRACE_WRITE,
    "ReopenDebugCase": Permissions.TRACE_WRITE,
    "GetDebugCase": Permissions.TRACE_READ,
    "QueryDebugCases": Permissions.TRACE_READ,
    "QueryRecurringFaults": Permissions.TRACE_READ,
    "MatchDuckDB": Permissions.BRAIN_READ,
    "ListTenants": Permissions.ADMIN_READ,
    "AdminSearchTraces": Permissions.ADMIN_READ,
    "AdminGetTraceDetails": Permissions.ADMIN_READ,
    "AdminGetSystemAnalytics": Permissions.ADMIN_READ,
    "AdminGetMemoryLayerStats": Permissions.ADMIN_READ,
    "AdminGetFilterOptions": Permissions.ADMIN_READ,
    "AdminGetSessionTraces": Permissions.ADMIN_READ,
    "AdminGetCells": Permissions.ADMIN_READ,
    "AdminGetAnalyticsSummary": Permissions.ADMIN_READ,
}


def test_rpc_permission_map_equals_full_generated_descriptor_surface() -> None:
    methods = brain_pb2.DESCRIPTOR.services_by_name["BrainService"].methods
    descriptor_names = {method.name for method in methods}

    assert set(_EXPECTED_DESCRIPTOR_PERMISSIONS) == descriptor_names
    assert RPC_PERMISSION_MAP == _EXPECTED_DESCRIPTOR_PERMISSIONS
