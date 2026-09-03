"""Legacy Brain payload imports plus blackboard and DuckDB payloads."""

import ipaddress
import re
from urllib.parse import parse_qs, urlsplit

from contextunity.core.sdk.types import StrictPayloadModel
from contextunity.core.types import JsonDict, is_object_dict
from pydantic import Field, field_validator, model_validator

from .conversation_history import (
    AppendConversationRecordPayload,
    ApplyConversationRetentionPayload,
    GetConversationHistoryStatsPayload,
    QueryConversationHistoryPayload,
)
from .terminal_trace import (
    LogTracePayload,
    TerminalExecutionTracePayload,
    validate_terminal_artifact_binding,
)
from .terminal_trace_control import (
    BrainReadEvidencePayload,
    ChronosDecisionPayload,
    FinalVerdictPayload,
    GraphCycleEvidencePayload,
    ToolEffectReceiptPayload,
    TraceControlEvidencePayload,
)
from .terminal_trace_steps import (
    CanonicalEvidenceRef,
    PromptEvidencePayload,
    TraceReplanRequestPayload,
    TraceStepPayload,
    TraceUsagePayload,
    validate_guidance_step_placement,
)

__all__ = [
    "AppendConversationRecordPayload",
    "ApplyConversationRetentionPayload",
    "ApplyExecutionTraceRetentionPayload",
    "BrainReadEvidencePayload",
    "CanonicalEvidenceRef",
    "ChronosDecisionPayload",
    "FinalVerdictPayload",
    "GetConversationHistoryStatsPayload",
    "GraphCycleEvidencePayload",
    "LogTracePayload",
    "MatchDuckDBPayload",
    "PromptEvidencePayload",
    "PruneExpiredBlackboardPayload",
    "QueryConversationHistoryPayload",
    "ReadBlackboardPayload",
    "TerminalExecutionTracePayload",
    "ToolEffectReceiptPayload",
    "TraceControlEvidencePayload",
    "TraceReplanRequestPayload",
    "TraceStepPayload",
    "TraceUsagePayload",
    "WriteBlackboardPayload",
    "validate_guidance_step_placement",
    "validate_terminal_artifact_binding",
]


class ApplyExecutionTraceRetentionPayload(StrictPayloadModel):
    """Tenant-scoped age policy for terminal Execution Trace retention."""

    tenant_id: str = Field(min_length=1, max_length=128)
    older_than_days: int = Field(default=30, ge=0, le=36500)


class WriteBlackboardPayload(StrictPayloadModel):
    """Payload for WriteBlackboard RPC."""

    tenant_id: str = Field(min_length=1)
    scope_path: str
    content: JsonDict
    metadata: JsonDict = Field(default_factory=dict)
    ttl_seconds: int | None = None
    created_by: str | None = None


class ReadBlackboardPayload(StrictPayloadModel):
    """Payload for ReadBlackboard RPC."""

    ids: list[str]


class PruneExpiredBlackboardPayload(StrictPayloadModel):
    """Payload for PruneExpiredBlackboard RPC."""

    tenant_id: str = Field(min_length=1)


_MATCH_DUCKDB_S3_HOST = re.compile(
    r"^(?:[a-z0-9][a-z0-9.-]*\.)?s3"
    r"(?:[.-][a-z0-9-]+|\.dualstack\.[a-z0-9-]+|-accelerate(?:\.dualstack)?)?"
    r"\.amazonaws\.com$"
)
_MATCH_DUCKDB_R2_HOST = re.compile(r"^[0-9a-f]{32}\.r2\.cloudflarestorage\.com$")
_MATCH_DUCKDB_SIGNATURE = re.compile(r"^[0-9a-fA-F]{64}$")
_MATCH_DUCKDB_CREDENTIAL = re.compile(r"^[^/]+/\d{8}/[^/]+/s3/aws4_request$")


def _is_match_duckdb_object_host(hostname: str) -> bool:
    """Accept only S3 virtual/path-style and Cloudflare R2 object endpoints."""
    return bool(
        _MATCH_DUCKDB_S3_HOST.fullmatch(hostname) or _MATCH_DUCKDB_R2_HOST.fullmatch(hostname)
    )


class MatchDuckDBPayload(StrictPayloadModel):
    """Payload for MatchDuckDB RPC (HTTPS, SigV4-presigned object URLs only)."""

    tenant_id: str
    unmatched_url: str
    canonical_url: str
    leftovers_put_url: str

    @field_validator("unmatched_url", "canonical_url", "leftovers_put_url")
    @classmethod
    def _require_presigned_object_url(cls, value: str) -> str:
        parsed = urlsplit(value)
        query = parse_qs(parsed.query, keep_blank_values=True)
        try:
            address = ipaddress.ip_address(parsed.hostname or "")
        except ValueError:
            address = None
        hostname = (parsed.hostname or "").lower()
        required = {
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Date": None,
            "X-Amz-Expires": None,
            "X-Amz-SignedHeaders": None,
            "X-Amz-Credential": None,
            "X-Amz-Signature": None,
        }
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in (None, 443)
            or parsed.fragment
            or parsed.path in ("", "/")
            or not hostname
            or not _is_match_duckdb_object_host(hostname)
            or (address is not None and not address.is_global)
            or any(len(query.get(key, [])) != 1 for key in required)
            or query["X-Amz-Algorithm"][0] != "AWS4-HMAC-SHA256"
            or not re.fullmatch(r"\d{8}T\d{6}Z", query["X-Amz-Date"][0])
            or not query["X-Amz-Expires"][0].isdigit()
            or not 1 <= int(query["X-Amz-Expires"][0]) <= 604800
            or "host"
            not in {item.strip().lower() for item in query["X-Amz-SignedHeaders"][0].split(";")}
            or not _MATCH_DUCKDB_CREDENTIAL.fullmatch(query["X-Amz-Credential"][0])
            or query["X-Amz-Credential"][0].split("/")[1] != query["X-Amz-Date"][0][:8]
            or not _MATCH_DUCKDB_SIGNATURE.fullmatch(query["X-Amz-Signature"][0])
        ):
            raise ValueError("MatchDuckDB URLs must be HTTPS SigV4 presigned object URLs")
        return value

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_url_keys(cls, data: object) -> object:
        """Accept legacy alias keys (``url_unmatched``, etc.) from older clients."""
        if not is_object_dict(data):
            return data
        raw = dict(data)
        if "unmatched_url" not in raw and "url_unmatched" in raw:
            raw["unmatched_url"] = raw["url_unmatched"]
        if "canonical_url" not in raw and "url_canonical" in raw:
            raw["canonical_url"] = raw["url_canonical"]
        if "leftovers_put_url" not in raw and "url_leftovers_put" in raw:
            raw["leftovers_put_url"] = raw["url_leftovers_put"]
        _ = raw.pop("url_unmatched", None)
        _ = raw.pop("url_canonical", None)
        _ = raw.pop("url_leftovers_put", None)
        return raw
