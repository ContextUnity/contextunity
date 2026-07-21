"""Telemetry event schemas."""

from typing_extensions import TypedDict

# ── Telemetry Event Schemas ──────────────────────────────────────

# JSON-serializable telemetry payload — structured data for observability.
TelemetryValue = (
    str | int | float | bool | None | dict[str, "TelemetryValue"] | list["TelemetryValue"]
)


class LLMUsageData(TypedDict, total=False):
    """Token counts, cost estimate, and model identifier attached to ``llm_end`` telemetry events."""

    model: str
    result: str
    input_tokens: int
    output_tokens: int
    total_cost: float
    estimated: bool


class ToolErrorData(TypedDict, total=False):
    """Error details attached to ``tool_error`` telemetry events with retry eligibility flag."""

    message: str
    details: str
    code: str
    retryable: bool


class ToolTelemetryPayload(TypedDict, total=False):
    """Full tool invocation record: status, timing, binding provenance, and result/error payload."""

    status: str
    duration_ms: int
    tool_kind: str
    tool_binding: str
    handler: str
    source: str
    toolkit: str | None
    args: object
    result: object
    error: ToolErrorData | None


class LLMStartEventData(TypedDict, total=False):
    """Model identifier and prompt version sent with ``llm_start`` telemetry events."""

    model: str
    args: str
    prompt_version: str | None


class ToolTelemetryData(TypedDict, total=False):
    """Aggregated tool execution metrics written to trace spans — timing, provenance, and outcome."""

    status: str
    duration_ms: float
    tool_kind: str
    tool_binding: str
    handler: str
    source: str
    toolkit: str
    args: dict[str, str | int | float | bool | None]
    result: TelemetryValue
    error: TelemetryValue


class NodeEventData(TypedDict, total=False):
    """Payload for ``node_start`` / ``node_end`` events identifying the executing node."""

    node: str
    event: str


class TokenEventData(TypedDict, total=False):
    """Payload for incremental ``token`` events carrying streamed LLM output chunks."""

    content: str
