"""Zero Platform Tools — PII anonymization executors for compiled graph nodes.

Registers zero_anonymize, zero_deanonymize, zero_scan_pii,
zero_process_prompt into PlatformToolRegistry.
"""

from __future__ import annotations

from typing import Literal

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field

from .helpers.base import resolve_tenant_from_state
from .helpers.contracts import PlatformResult, PlatformState
from .helpers.registration import ToolRegistrationSpec, register_tool_specs
from .helpers.state import (
    get_last_message_text,
    get_text_from_state,
)

logger = get_contextunit_logger(__name__)


# ── Config Schemas ──────────────────────────────────────────────────


class ZeroAnonymizeConfig(BaseModel, frozen=True):
    """Config for zero_anonymize tool."""

    model_config = {"extra": "forbid"}

    entity_types: list[str] = Field(default_factory=lambda: ["EMAIL", "PHONE", "NAME"])
    strategy: Literal["mask", "hash", "redact"] = "mask"


class ZeroDeanonymizeConfig(BaseModel, frozen=True):
    """Config for zero_deanonymize tool."""

    model_config = {"extra": "forbid"}

    session_id: str = ""


class ZeroScanPiiConfig(BaseModel, frozen=True):
    """Config for zero_scan_pii tool."""

    model_config = {"extra": "forbid"}

    sensitivity_threshold: float = Field(default=0.8, ge=0.0, le=1.0)
    entity_types: list[str] = Field(default_factory=list)


class ZeroProcessPromptConfig(BaseModel, frozen=True):
    """Config for zero_process_prompt tool."""

    model_config = {"extra": "forbid"}

    mode: Literal["anonymize", "scan_only"] = "anonymize"
    preserve_format: bool = True


# ── Executor Functions ──────────────────────────────────────────────


def _get_zero_client(tenant_id: str):
    """Get ZeroClient for a tenant."""
    from contextunity.core.sdk import ZeroClient

    from contextunity.router.core.brain_token import get_brain_service_token

    return ZeroClient(tenant_id=tenant_id, token=get_brain_service_token())


async def _zero_anonymize_executor(
    state: PlatformState, config: ZeroAnonymizeConfig
) -> PlatformResult:
    """Anonymize PII in content."""
    tenant_id = resolve_tenant_from_state(state, binding="zero_anonymize")
    content = get_text_from_state(state, "final_output")

    client = _get_zero_client(tenant_id)
    result = await client.anonymize(
        content=str(content), entity_types=config.entity_types, strategy=config.strategy
    )
    return {"anonymized": result}


async def _zero_deanonymize_executor(
    state: PlatformState, config: ZeroDeanonymizeConfig
) -> PlatformResult:
    """Restore anonymized content."""
    tenant_id = resolve_tenant_from_state(state, binding="zero_deanonymize")
    content = state.get("anonymized_content", "")
    session_id = config.session_id or state.get("session_id", "")

    client = _get_zero_client(tenant_id)
    result = await client.deanonymize(content=str(content), session_id=session_id)
    return {"deanonymized": result}


async def _zero_scan_pii_executor(
    state: PlatformState, config: ZeroScanPiiConfig
) -> PlatformResult:
    """Scan for PII without modifying content."""
    tenant_id = resolve_tenant_from_state(state, binding="zero_scan_pii")
    content = get_text_from_state(state, "final_output")

    client = _get_zero_client(tenant_id)
    result = await client.scan_pii(
        content=str(content),
        sensitivity_threshold=config.sensitivity_threshold,
        entity_types=config.entity_types,
    )
    return {"pii_findings": result}


async def _zero_process_prompt_executor(
    state: PlatformState, config: ZeroProcessPromptConfig
) -> PlatformResult:
    """Sanitize a prompt for PII before LLM submission."""
    tenant_id = resolve_tenant_from_state(state, binding="zero_process_prompt")
    prompt = get_last_message_text(state)

    client = _get_zero_client(tenant_id)
    result = await client.process_prompt(
        prompt=prompt, mode=config.mode, preserve_format=config.preserve_format
    )
    return {"processed_prompt": result}


# ── Registration ────────────────────────────────────────────────────


def register_zero_tools(registry) -> None:
    """Register all Zero tools into a PlatformToolRegistry."""
    register_tool_specs(
        registry,
        [
            ToolRegistrationSpec(
                binding="zero_anonymize",
                executor=_zero_anonymize_executor,
                config_schema=ZeroAnonymizeConfig,
                required_scopes=["zero:anonymize"],
            ),
            ToolRegistrationSpec(
                binding="zero_deanonymize",
                executor=_zero_deanonymize_executor,
                config_schema=ZeroDeanonymizeConfig,
                required_scopes=["zero:deanonymize"],
            ),
            ToolRegistrationSpec(
                binding="zero_scan_pii",
                executor=_zero_scan_pii_executor,
                config_schema=ZeroScanPiiConfig,
                required_scopes=["zero:check_pii"],
            ),
            ToolRegistrationSpec(
                binding="zero_process_prompt",
                executor=_zero_process_prompt_executor,
                config_schema=ZeroProcessPromptConfig,
                required_scopes=["zero:anonymize"],
            ),
        ],
    )


__all__ = ["register_zero_tools", "ZeroAnonymizeConfig"]
