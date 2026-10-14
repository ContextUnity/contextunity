"""Core data models for ContextUnit SDK.

These are Pydantic models used for SDK operations.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CLASSIFICATION_MAX_OPTIONS = 10
CLASSIFICATION_MAX_SUBJECT_CHARS = 2048
CLASSIFICATION_MAX_DESCRIPTION_CHARS = 512
_CLASSIFICATION_MAX_CONTEXT_CHARS = 2048


class CotStep(BaseModel):
    """Chain of Thought step for agent reasoning."""

    agent: str
    action: str
    status: str = "pending"
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class UnitMetrics(BaseModel):
    """Metrics for tracking unit processing costs and performance."""

    latency_ms: int = 0
    cost_usd: float = 0.0
    tokens_used: int = 0
    cost_limit_usd: float = 0.0

    # Observability — set by Router / client for deeper traceability
    network_ms: int = 0  # gRPC round-trip latency (measured by caller)
    wall_ms: int = 0  # Router-side wall-clock execution time


class SecurityScopes(BaseModel):
    """Capability-based access control scopes."""

    read: list[str] = Field(default_factory=list)
    write: list[str] = Field(default_factory=list)


class ClassificationOption(BaseModel):
    """One stable authorized option and its bounded description."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    option_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]*$")
    description: str = Field(min_length=1, max_length=CLASSIFICATION_MAX_DESCRIPTION_CHARS)

    @field_validator("description")
    @classmethod
    def _description_is_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("option descriptions must not be blank")
        return value


class ClassificationRequest(BaseModel):
    """Bound a subject and optional context to authorized options and a threshold override."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    subject: str = Field(min_length=1, max_length=CLASSIFICATION_MAX_SUBJECT_CHARS)
    context: str | None = Field(default=None, max_length=_CLASSIFICATION_MAX_CONTEXT_CHARS)
    instructions: str | None = Field(default=None, max_length=_CLASSIFICATION_MAX_CONTEXT_CHARS)
    options: list[ClassificationOption] = Field(min_length=0, max_length=CLASSIFICATION_MAX_OPTIONS)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0, allow_inf_nan=False)

    @field_validator("subject")
    @classmethod
    def _subject_is_nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("classification subject must not be blank")
        return value

    @field_validator("context")
    @classmethod
    def _context_is_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("classification context must not be blank")
        return value

    @field_validator("instructions")
    @classmethod
    def _instructions_are_nonblank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("classification instructions must not be blank")
        return value

    @field_validator("options")
    @classmethod
    def _option_ids_are_unique(cls, value: list[ClassificationOption]) -> list[ClassificationOption]:
        ids = [option.option_id for option in value]
        if len(ids) != len(set(ids)):
            raise ValueError("classification option IDs must be unique")
        return value


class ClassificationResult(BaseModel):
    """Closed classification outcome with an optional diagnostic confidence."""

    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        hide_input_in_errors=True,
    )

    status: Literal["selected", "no_match", "uncertain"]
    selected_option_id: str | None
    reason_code: Literal["selected", "no_match", "uncertain", "invalid_candidate_id"]
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    margin: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _selection_shape(self) -> ClassificationResult:
        if self.status == "selected":
            if self.selected_option_id is None:
                raise ValueError("selected results require exactly one option ID")
        elif self.selected_option_id is not None:
            raise ValueError("non-selection results must not contain an option ID")
        if self.status == "uncertain":
            if self.reason_code not in ("uncertain", "invalid_candidate_id"):
                raise ValueError("uncertain results require an uncertain reason code")
        elif self.reason_code != self.status:
            raise ValueError("reason code must match the closed result status")
        return self


def validate_classification_result(
    result: ClassificationResult,
    request: ClassificationRequest,
) -> ClassificationResult:
    """Require selected output to remain inside the request's authorized option set."""
    if result.status == "selected" and result.selected_option_id not in {
        option.option_id for option in request.options
    }:
        raise ValueError("selected option ID is not in the submitted options")
    return result


__all__ = [
    "CLASSIFICATION_MAX_OPTIONS",
    "CLASSIFICATION_MAX_SUBJECT_CHARS",
    "CLASSIFICATION_MAX_DESCRIPTION_CHARS",
    "ClassificationOption",
    "ClassificationRequest",
    "ClassificationResult",
    "validate_classification_result",
    "CotStep",
    "SecurityScopes",
    "UnitMetrics",
]
