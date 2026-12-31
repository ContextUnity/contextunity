"""Strongly-typed Pydantic models for multimodal model contracts.
This module defines the runtime entities used by the multimodal model interface.
All types are Pydantic for validation and runtime type safety.
"""

from __future__ import annotations

from enum import Enum
from typing import ClassVar, Literal

from contextunity.core.exceptions import ContextUnityError, register_error
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.sdk.types import ClassificationResult
from contextunity.core.types import JsonDict, WireValue
from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator

from contextunity.router.core.types import StructDataValue


# ---- Model Type Discriminator ----
class ModelType(str, Enum):
    """Discriminator for model registry variants."""

    LLM = "llm"  # Text generation (chat, completion, reasoning)
    EMBEDDINGS = "embeddings"  # Vector embeddings
    CLASSIFIER = "classifier"  # Non-autoregressive choice and score decisions


ModelPoolStrategy = Literal["fallback", "first_win", "parallel"]
"""Execution strategy selected for a model pool."""

BillingMode = Literal["api", "subscription"]
"""Who pays for a call. Subscription calls carry token counts and no monetary value."""


class ModelCapability(str, Enum):
    """Declared operation supported by a Router model."""

    TEXT_GENERATION = "text_generation"
    EMBEDDING = "embedding"
    CLASSIFICATION = "classification"
    STRUCTURED_OUTPUT = "structured_output"
    TOOL_CALLING = "tool_calling"


# ---- Response Format ----
class ResponseFormat(str, Enum):
    """Strict output contract for LLM nodes.

    When ``json_object`` is requested but the model returns invalid JSON,
    ``ModelResponseFormatError`` is raised as a fatal contract failure.
    """

    TEXT = "text"
    JSON_OBJECT = "json_object"


# ---- Part Types (Discriminated Union) ----
class ModelPart(BaseModel):
    """Base class for model input parts (text, image, audio)."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    kind: str


class TextPart(ModelPart):
    """Text input part with its provider-bound message channel."""

    kind: str = "text"
    role: Literal["system", "user", "assistant", "tool"] = "user"
    text: str


class ImagePart(ModelPart):
    """Image input part."""

    kind: str = "image"
    mime: str
    data_b64: str | None = None
    uri: str | None = None


class AudioPart(ModelPart):
    """Audio input part."""

    kind: str = "audio"
    mime: str
    data_b64: str | None = None
    uri: str | None = None
    sample_rate_hz: int | None = None


class VideoPart(ModelPart):
    """Video input part."""

    kind: str = "video"
    mime: str
    data_b64: str | None = None
    uri: str | None = None


# ---- Request/Response Types ----
class ModelCapabilities(BaseModel):
    """Model capabilities declaration."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    supports_text: bool = True
    supports_image: bool = False
    supports_audio: bool = False
    supports_video: bool = False

    def supports(self, required: set[str]) -> bool:
        """Check if this model supports all required modalities."""
        mapping = {
            "text": self.supports_text,
            "image": self.supports_image,
            "audio": self.supports_audio,
            "video": self.supports_video,
        }
        return all(mapping.get(mod, False) for mod in required)


class ModelRequest(BaseModel):
    """Multimodal model request."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    parts: list[ModelPart] = Field(default_factory=list, min_length=1)
    system: str | None = None
    metadata: dict[str, StructDataValue] = Field(default_factory=dict)

    # Generation controls (legacy — prefer provider_config)
    temperature: float | None = None
    max_output_tokens: int | None = None  # None = use model default
    timeout_sec: float | None = None
    max_retries: int | None = None

    # Response format (for JSON mode)
    response_format: Literal["text", "json_object"] | None = None

    # Provider-specific config passed through from manifest node config.
    # Each provider validates this dict via its own Pydantic model
    # (see modules/models/llm/types.py).
    provider_config: dict[str, WireValue] = Field(default_factory=dict)

    def required_modalities(self) -> set[str]:
        """Extract the set of required modalities from parts."""
        return {part.kind for part in self.parts}

    def to_text_prompt(self, *, include_system: bool = False) -> str:
        """Concatenate text-only parts (and optionally the system prompt) into a single plain string."""
        text_parts: list[str] = []
        if include_system and isinstance(self.system, str) and self.system.strip():
            text_parts.append(self.system.strip())
        for part in self.parts:
            if isinstance(part, TextPart) and part.text:
                text_parts.append(part.text)
        return "\n\n".join(text_parts).strip()


class UsageStats(BaseModel):
    """Token usage statistics."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None

    # Provider-specific costs if available
    input_cost: float | None = None
    output_cost: float | None = None
    total_cost: float | None = None
    cost_micros: int | None = Field(default=None, ge=0)
    provider_details: ProviderUsageDetails | None = None
    billing_mode: BillingMode = "api"

    @model_validator(mode="after")
    def _subscription_has_no_cost(self) -> "UsageStats":
        costs = (self.input_cost, self.output_cost, self.total_cost, self.cost_micros)
        if self.billing_mode == "subscription" and any(cost is not None for cost in costs):
            raise ValueError("subscription usage carries no monetary cost")
        return self

    def estimate_cost(self, model_name: str) -> "UsageStats":
        """Fill in token cost fields from the canonical model-price catalog."""
        if self.total_cost is not None or self.billing_mode == "subscription":
            return self  # Already set by provider, or not billed per call

        from contextunity.router.modules.models.pricing import calculate_model_cost

        estimate = calculate_model_cost(
            model_name,
            self.input_tokens or 0,
            self.output_tokens or 0,
            phase="settlement",
            provider_details=self.provider_details,
        )
        if estimate is None:
            return self

        self.input_cost = float(estimate.input_cost)
        self.output_cost = float(estimate.output_cost)
        self.total_cost = float(estimate.total_cost)
        return self


class ClassifierResponse(BaseModel):
    """Router-owned classification output with optional provider usage."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    result: ClassificationResult
    usage: UsageStats | None = None


class ProviderInfo(BaseModel):
    """Normalized provider information."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    provider: str
    model_name: str
    model_key: str
    response_model: StrictStr | None = Field(default=None, min_length=1, max_length=256)


class VisibleToolCall(BaseModel):
    """Closed parsed provider-visible tool-call envelope."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    call_id: str | None = Field(default=None, max_length=256)
    name: str = Field(min_length=1, max_length=256)
    arguments: JsonDict


class ModelResponse(BaseModel):
    """Complete generation result returned by a provider’s ``_generate()`` method."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    text: str
    visible_tool_calls: list[VisibleToolCall] = Field(default_factory=list, max_length=64)
    usage: UsageStats | None = None
    raw_provider: ProviderInfo


# ---- Stream Event Types (Discriminated Union) ----
class ModelStreamEvent(BaseModel):
    """Base class for streaming events."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    event_type: str


class TextDeltaEvent(ModelStreamEvent):
    """Incremental text delta."""

    event_type: str = "text_delta"
    delta: str


class FinalTextEvent(ModelStreamEvent):
    """Final complete text."""

    event_type: str = "final_text"
    text: str


class UsageEvent(ModelStreamEvent):
    """Trailing stream event carrying token usage and cost data."""

    event_type: str = "usage"
    usage: UsageStats


class ErrorEvent(ModelStreamEvent):
    """Error during generation."""

    event_type: str = "error"
    error: str
    provider_info: ProviderInfo | None = None


# ---- Error Types ----
@register_error("ROUTER_MODEL_ERROR")
class ModelError(ContextUnityError):
    """Base exception for model-related errors."""

    code: str = "ROUTER_MODEL_ERROR"
    message: str = "Model invocation failed"

    def __init__(
        self,
        message: str,
        provider_info: ProviderInfo | None = None,
        code: str | None = None,
        **kwargs: object,
    ) -> None:
        """Store the error *message* and optional *provider_info* for diagnostics."""
        super().__init__(message=message, code=code, **kwargs)
        self.provider_info: ProviderInfo | None = provider_info


@register_error("ROUTER_MODEL_AUTHENTICATION")
class ModelAuthenticationError(ModelError):
    """Raised when provider credentials are missing or rejected."""

    code: str = "ROUTER_MODEL_AUTHENTICATION"
    message: str = "Model provider authentication failed"


@register_error("ROUTER_MODEL_CAPABILITY")
class ModelCapabilityError(ModelError):
    """Raised when a model doesn't support required modalities."""

    code: str = "ROUTER_MODEL_CAPABILITY"
    message: str = "Model does not support required modalities"


@register_error("ROUTER_MODEL_EXHAUSTED")
class ModelExhaustedError(ModelError):
    """Raised when all candidate models fail for reasons other than capability mismatch."""

    code: str = "ROUTER_MODEL_EXHAUSTED"
    message: str = "All candidate models failed"


@register_error("ROUTER_MODEL_TIMEOUT")
class ModelTimeoutError(ModelError):
    """Raised on generation timeout."""

    code: str = "ROUTER_MODEL_TIMEOUT"
    message: str = "Model generation timed out"


@register_error("ROUTER_MODEL_RATE_LIMIT")
class ModelRateLimitError(ModelError):
    """Raised on rate limiting (transient, can retry after delay)."""

    code: str = "ROUTER_MODEL_RATE_LIMIT"
    message: str = "Model rate limited, retry later"


@register_error("ROUTER_MODEL_QUOTA_EXHAUSTED")
class ModelQuotaExhaustedError(ModelError):
    """Raised when API quota/billing is exhausted (NOT transient, should fallback immediately)."""

    code: str = "ROUTER_MODEL_QUOTA_EXHAUSTED"
    message: str = "Model API quota exhausted"


@register_error("ROUTER_MODEL_RESPONSE_FORMAT")
class ModelResponseFormatError(ModelError):
    """Raised when the model returns a response that violates the requested format.

    A requested ``json_object`` response must contain valid JSON. Schema failures
    terminate pool execution without retry.
    """

    code: str = "ROUTER_MODEL_RESPONSE_FORMAT"
    message: str = "Model response format violation"


@register_error("ROUTER_MODEL_BUDGET_EXCEEDED")
class ModelBudgetExceededError(ModelError):
    """Raised when invocation, pool, or project cost exceeds its budget ceiling."""

    code: str = "ROUTER_MODEL_BUDGET_EXCEEDED"
    message: str = "Model budget exceeded"


# ---- Type Exports ----
__all__ = [
    "ModelType",
    "ModelPoolStrategy",
    "BillingMode",
    "ModelCapability",
    "ResponseFormat",
    "ModelPart",
    "TextPart",
    "ImagePart",
    "AudioPart",
    "VideoPart",
    "ModelCapabilities",
    "ModelRequest",
    "UsageStats",
    "ProviderInfo",
    "ModelResponse",
    "ClassifierResponse",
    "ModelStreamEvent",
    "TextDeltaEvent",
    "FinalTextEvent",
    "UsageEvent",
    "ErrorEvent",
    "ModelError",
    "ModelAuthenticationError",
    "ModelCapabilityError",
    "ModelExhaustedError",
    "ModelTimeoutError",
    "ModelRateLimitError",
    "ModelQuotaExhaustedError",
    "ModelResponseFormatError",
    "ModelBudgetExceededError",
]
