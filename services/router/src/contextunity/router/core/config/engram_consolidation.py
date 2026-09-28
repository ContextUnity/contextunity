"""C0 configuration owner for Router Engram consolidation."""

from __future__ import annotations

from typing import ClassVar, Final, Literal

from contextunity.core.model_reference import validate_model_reference
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class EngramConsolidationSettings(BaseModel):
    """Strict C0 controls for the default-off Router Engram cycle."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    enabled: bool = False
    interval_seconds: int = Field(default=3_600, ge=60, le=86_400)
    window_seconds: int = Field(default=86_400, ge=3_600, le=604_800)
    max_targets_per_tick: int = Field(default=1, ge=1, le=16)
    max_source_refs: int = Field(default=32, ge=1, le=64)
    max_input_tokens: int = Field(default=8_192, ge=512, le=32_768)
    max_output_tokens: int = Field(default=1_024, ge=1, le=4_096)
    max_output_bytes: int = Field(default=65_536, ge=1_024, le=262_144)
    max_cost_usd: float = Field(default=0.05, gt=0, le=1, allow_inf_nan=False)
    timeout_seconds: int = Field(default=60, ge=1, le=120)
    model_id: str | None = Field(default=None, min_length=1)
    capture: Literal["disabled", "brain_protected"] = "disabled"
    capture_failure_policy: Literal["required", "best_effort"] = "required"
    capture_lifecycle_profile_id: str | None = Field(default=None, min_length=1)

    @field_validator("model_id", mode="after")
    @classmethod
    def validate_model_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return validate_model_reference(value, field_name="engram_consolidation.model_id")

    @model_validator(mode="after")
    def validate_c0_policy(self) -> EngramConsolidationSettings:
        if self.window_seconds % self.interval_seconds:
            raise ValueError("Engram consolidation window must be a multiple of its interval")
        if self.capture == "brain_protected" and self.capture_lifecycle_profile_id is None:
            raise ValueError("brain_protected capture requires a lifecycle profile")
        if self.capture == "disabled" and self.capture_lifecycle_profile_id is not None:
            raise ValueError("disabled capture cannot set a lifecycle profile")
        return self

    def effective_model_id(self, default_llm: str) -> str:
        """Use the Engram override when present, otherwise the Router C0 default."""
        return self.model_id or default_llm


ENGRAM_CONSOLIDATION_ENV_MAPPINGS: Final[dict[str, str]] = {
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_ENABLED": "memory.engram_consolidation.enabled",
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_INTERVAL_SECONDS": (
        "memory.engram_consolidation.interval_seconds"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_WINDOW_SECONDS": (
        "memory.engram_consolidation.window_seconds"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_TARGETS_PER_TICK": (
        "memory.engram_consolidation.max_targets_per_tick"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_SOURCE_REFS": (
        "memory.engram_consolidation.max_source_refs"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_INPUT_TOKENS": (
        "memory.engram_consolidation.max_input_tokens"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_OUTPUT_TOKENS": (
        "memory.engram_consolidation.max_output_tokens"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_OUTPUT_BYTES": (
        "memory.engram_consolidation.max_output_bytes"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_COST_USD": (
        "memory.engram_consolidation.max_cost_usd"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_TIMEOUT_SECONDS": (
        "memory.engram_consolidation.timeout_seconds"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MODEL_ID": "memory.engram_consolidation.model_id",
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_CAPTURE": "memory.engram_consolidation.capture",
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_CAPTURE_FAILURE_POLICY": (
        "memory.engram_consolidation.capture_failure_policy"
    ),
    "CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_CAPTURE_LIFECYCLE_PROFILE_ID": (
        "memory.engram_consolidation.capture_lifecycle_profile_id"
    ),
}
