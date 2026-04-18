"""Zero Platform Tools — PII anonymization executors for compiled graph nodes.

Registers zero_anonymize, zero_deanonymize, zero_scan_pii,
zero_process_prompt into PlatformToolRegistry.
"""

from __future__ import annotations

from typing import Any, Literal

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field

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


def _get_zero_client(tenant_id: str = "default"):
    """Get ZeroClient for a tenant."""
    from contextunity.core.sdk import ZeroClient

    from contextunity.router.core.brain_token import get_brain_service_token

    return ZeroClient(tenant_id=tenant_id, token=get_brain_service_token())


async def _zero_anonymize_executor(
    state: dict[str, Any], config: ZeroAnonymizeConfig
) -> dict[str, Any]:
    """Anonymize PII in content."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_zero_client(tenant_id)
    result = await client.anonymize(
        content=str(content), entity_types=config.entity_types, strategy=config.strategy
    )
    return {"anonymized": result}


async def _zero_deanonymize_executor(
    state: dict[str, Any], config: ZeroDeanonymizeConfig
) -> dict[str, Any]:
    """Restore anonymized content."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    content = state.get("anonymized_content", "")
    session_id = config.session_id or state.get("session_id", "")

    client = _get_zero_client(tenant_id)
    result = await client.deanonymize(content=str(content), session_id=session_id)
    return {"deanonymized": result}


async def _zero_scan_pii_executor(
    state: dict[str, Any], config: ZeroScanPiiConfig
) -> dict[str, Any]:
    """Scan for PII without modifying content."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    content = state.get("final_output", "")

    client = _get_zero_client(tenant_id)
    result = await client.scan_pii(
        content=str(content),
        sensitivity_threshold=config.sensitivity_threshold,
        entity_types=config.entity_types,
    )
    return {"pii_findings": result}


async def _zero_process_prompt_executor(
    state: dict[str, Any], config: ZeroProcessPromptConfig
) -> dict[str, Any]:
    """Sanitize a prompt for PII before LLM submission."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    messages = state.get("messages", [])
    prompt = ""
    if messages:
        last = messages[-1]
        prompt = last.get("content", str(last)) if isinstance(last, dict) else str(last)

    client = _get_zero_client(tenant_id)
    result = await client.process_prompt(
        prompt=prompt, mode=config.mode, preserve_format=config.preserve_format
    )
    return {"processed_prompt": result}


# ── Registration ────────────────────────────────────────────────────


def register_zero_tools(registry) -> None:
    """Register all Zero tools into a PlatformToolRegistry."""
    registry.register(
        "zero_anonymize", _zero_anonymize_executor, ZeroAnonymizeConfig, ["zero:anonymize"]
    )
    registry.register(
        "zero_deanonymize", _zero_deanonymize_executor, ZeroDeanonymizeConfig, ["zero:deanonymize"]
    )
    registry.register(
        "zero_scan_pii", _zero_scan_pii_executor, ZeroScanPiiConfig, ["zero:check_pii"]
    )
    registry.register(
        "zero_process_prompt",
        _zero_process_prompt_executor,
        ZeroProcessPromptConfig,
        ["zero:anonymize"],
    )


__all__ = ["register_zero_tools", "ZeroAnonymizeConfig"]
