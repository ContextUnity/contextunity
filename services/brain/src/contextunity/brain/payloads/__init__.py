"""Brain-owned strict payload models outside Core-owned RPC contracts."""

from .admin import (
    AdminGetAnalyticsSummaryPayload,
    AdminGetCellsPayload,
    AdminGetFilterOptionsPayload,
    AdminGetMemoryLayerStatsPayload,
    AdminGetSessionTracesPayload,
    AdminGetSystemAnalyticsPayload,
    AdminGetTraceDetailsPayload,
    AdminSearchTracesPayload,
    ListTenantsPayload,
)
from .conversation_history import (
    AppendConversationRecordPayload,
    ApplyConversationRetentionPayload,
    GetConversationHistoryStatsPayload,
    QueryConversationHistoryPayload,
)
from .embedding import (
    ClaimCellEmbeddingJobsPayload,
    EmbedClaimedCellPayload,
    EnqueueCellEmbeddingPayload,
    FailCellEmbeddingJobPayload,
    GetCellEmbeddingStatusPayload,
    GetEmbeddingCapabilityPayload,
)
from .knowledge import GetCellPayload, QueryCellsPayload, UpsertCellPayload
from .memory import (
    ApplyExecutionTraceRetentionPayload,
    MatchDuckDBPayload,
    PruneExpiredBlackboardPayload,
    ReadBlackboardPayload,
    WriteBlackboardPayload,
)
from .outcomes import OutcomeObservationPayload, ReportOutcomeObservationPayload
from .synapses import QuerySynapsesPayload, RecordSynapsePayload, UpdateSynapseQPayload
from .terminal_trace import LogTracePayload
from .trace_queries import (
    ArchiveExecutionTraceArtifactPayload,
    FinalizeExecutionTraceArtifactPayload,
    GetExecutionTraceArtifactPayload,
    GetTracesPayload,
    PurgeExecutionTraceArtifactPayload,
    ReserveExecutionTraceArtifactPayload,
    RestoreExecutionTraceArtifactPayload,
)
from .udb import (
    GetDebugCasePayload,
    QueryDebugCasesPayload,
    ReopenDebugCasePayload,
    ReportFaultOccurrencePayload,
    ReportMitigationAttemptPayload,
    ReportRecoveryEvidencePayload,
    ResolveDebugCasePayload,
)

__all__ = [
    "AppendConversationRecordPayload",
    "ApplyConversationRetentionPayload",
    "ApplyExecutionTraceRetentionPayload",
    "ArchiveExecutionTraceArtifactPayload",
    "AdminGetAnalyticsSummaryPayload",
    "AdminGetCellsPayload",
    "AdminGetFilterOptionsPayload",
    "AdminGetMemoryLayerStatsPayload",
    "AdminGetSessionTracesPayload",
    "AdminGetSystemAnalyticsPayload",
    "AdminGetTraceDetailsPayload",
    "AdminSearchTracesPayload",
    "ClaimCellEmbeddingJobsPayload",
    "EmbedClaimedCellPayload",
    "EnqueueCellEmbeddingPayload",
    "FailCellEmbeddingJobPayload",
    "FinalizeExecutionTraceArtifactPayload",
    "GetCellEmbeddingStatusPayload",
    "GetCellPayload",
    "GetConversationHistoryStatsPayload",
    "GetDebugCasePayload",
    "GetExecutionTraceArtifactPayload",
    "GetEmbeddingCapabilityPayload",
    "GetTracesPayload",
    "ListTenantsPayload",
    "LogTracePayload",
    "MatchDuckDBPayload",
    "OutcomeObservationPayload",
    "PruneExpiredBlackboardPayload",
    "PurgeExecutionTraceArtifactPayload",
    "QueryCellsPayload",
    "QueryConversationHistoryPayload",
    "QueryDebugCasesPayload",
    "QuerySynapsesPayload",
    "ReadBlackboardPayload",
    "RecordSynapsePayload",
    "ReserveExecutionTraceArtifactPayload",
    "RestoreExecutionTraceArtifactPayload",
    "ReopenDebugCasePayload",
    "ReportFaultOccurrencePayload",
    "ReportMitigationAttemptPayload",
    "ReportOutcomeObservationPayload",
    "ReportRecoveryEvidencePayload",
    "ResolveDebugCasePayload",
    "UpdateSynapseQPayload",
    "UpsertCellPayload",
    "WriteBlackboardPayload",
]
