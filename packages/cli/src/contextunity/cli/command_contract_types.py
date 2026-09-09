"""Types shared by CLI command contract registry domains."""

from __future__ import annotations

from typing import ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field

Capability = str | tuple[str, ...]
ServiceOwner = Literal["cli", "brain", "router", "worker", "shield", "forge", "core"]
OutputMode = Literal["rich", "json", "jsonl", "quiet"]


class CommandContract(BaseModel):
    """Typed contract for one CLI command behavior."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", frozen=True)

    command: str = Field(min_length=1)
    capability: Capability
    service_owner: ServiceOwner
    api_path: str = Field(min_length=1)
    tenant_behavior: str = Field(min_length=1)
    output_modes: tuple[OutputMode, ...] = Field(min_length=1)
    event_behavior: str = Field(min_length=1)
    local_parity: bool
    failure_behavior: str = Field(min_length=1)
    phase: str = Field(min_length=2)
