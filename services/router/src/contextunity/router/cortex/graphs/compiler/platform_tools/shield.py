"""Shield Platform Tools — executors for compiled graph nodes.

Registers shield_scan, shield_evaluate_policy, shield_check_compliance,
shield_record_audit, shield_encrypt, shield_decrypt into PlatformToolRegistry.
"""

from __future__ import annotations

from typing import Any, Literal

from contextunity.core import get_contextunit_logger
from pydantic import BaseModel, Field, field_validator

logger = get_contextunit_logger(__name__)


# Regex for safe key/policy references — no path traversal
_SAFE_REF_PATTERN = r"^[a-zA-Z0-9_-]+$"


# ── Config Schemas ──────────────────────────────────────────────────


class ShieldScanConfig(BaseModel, frozen=True):
    """Config for shield_scan tool."""

    model_config = {"extra": "forbid"}

    categories: list[str] = Field(default_factory=list)


class ShieldEvaluatePolicyConfig(BaseModel, frozen=True):
    """Config for shield_evaluate_policy tool."""

    model_config = {"extra": "forbid"}

    policy_ref: str = "default"
    action: Literal["check", "enforce", "audit"] = "check"

    @field_validator("policy_ref")
    @classmethod
    def validate_policy_ref(cls, v: str) -> str:
        import re

        if not re.match(_SAFE_REF_PATTERN, v):
            msg = f"Invalid policy_ref '{v}'. Must be alphanumeric with underscores/hyphens only."
            raise ValueError(msg)
        return v


class ShieldCheckComplianceConfig(BaseModel, frozen=True):
    """Config for shield_check_compliance tool."""

    model_config = {"extra": "forbid"}

    regulation: Literal["gdpr", "hipaa", "ccpa", "pci_dss"] = "gdpr"
    data_types: list[str] = Field(default_factory=list)


class ShieldRecordAuditConfig(BaseModel, frozen=True):
    """Config for shield_record_audit tool."""

    model_config = {"extra": "forbid"}

    event_type: Literal["access", "modification", "deletion", "login"] = "access"
    severity: Literal["info", "warning", "error", "critical"] = "info"


class ShieldEncryptConfig(BaseModel, frozen=True):
    """Config for shield_encrypt tool."""

    model_config = {"extra": "forbid"}

    algorithm: Literal["aes-256-gcm", "chacha20-poly1305"] = "aes-256-gcm"
    key_ref: str = "default"

    @field_validator("key_ref")
    @classmethod
    def validate_key_ref(cls, v: str) -> str:
        import re

        if not re.match(_SAFE_REF_PATTERN, v):
            msg = (
                f"Invalid key_ref '{v}'. "
                "Must be alphanumeric with underscores/hyphens only. "
                "Path separators are forbidden to prevent traversal attacks."
            )
            raise ValueError(msg)
        return v


class ShieldDecryptConfig(BaseModel, frozen=True):
    """Config for shield_decrypt tool."""

    model_config = {"extra": "forbid"}

    algorithm: Literal["aes-256-gcm", "chacha20-poly1305"] = "aes-256-gcm"
    key_ref: str = "default"

    @field_validator("key_ref")
    @classmethod
    def validate_key_ref(cls, v: str) -> str:
        import re

        if not re.match(_SAFE_REF_PATTERN, v):
            msg = (
                f"Invalid key_ref '{v}'. "
                "Must be alphanumeric with underscores/hyphens only. "
                "Path separators are forbidden to prevent traversal attacks."
            )
            raise ValueError(msg)
        return v


# ── Executor Functions ──────────────────────────────────────────────


def _get_shield_client(tenant_id: str = "default"):
    """Get ShieldClient for a tenant."""
    from contextunity.core.sdk import ShieldClient

    from contextunity.router.core.brain_token import get_brain_service_token

    return ShieldClient(tenant_id=tenant_id, token=get_brain_service_token())


async def _shield_scan_executor(state: dict[str, Any], config: ShieldScanConfig) -> dict[str, Any]:
    """Scan content for safety violations."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    content = state.get("final_output", "")
    if isinstance(content, dict):
        content = str(content)

    client = _get_shield_client(tenant_id)
    result = await client.scan(content=str(content), categories=config.categories)
    return {"scan_result": result, "safe": result.get("safe", True)}


async def _shield_evaluate_policy_executor(
    state: dict[str, Any], config: ShieldEvaluatePolicyConfig
) -> dict[str, Any]:
    """Evaluate a policy against current context."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    client = _get_shield_client(tenant_id)
    result = await client.evaluate_policy(policy_ref=config.policy_ref, action=config.action)
    return {"policy_result": result}


async def _shield_check_compliance_executor(
    state: dict[str, Any], config: ShieldCheckComplianceConfig
) -> dict[str, Any]:
    """Check regulatory compliance."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    client = _get_shield_client(tenant_id)
    result = await client.check_compliance(
        regulation=config.regulation, data_types=config.data_types
    )
    return {"compliance_result": result}


async def _shield_record_audit_executor(
    state: dict[str, Any], config: ShieldRecordAuditConfig
) -> dict[str, Any]:
    """Record an audit event."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    client = _get_shield_client(tenant_id)
    result = await client.record_audit(event_type=config.event_type, severity=config.severity)
    return {"audit_id": result.get("id", ""), "recorded": True}


async def _shield_encrypt_executor(
    state: dict[str, Any], config: ShieldEncryptConfig
) -> dict[str, Any]:
    """Encrypt data using Shield."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    data = state.get("final_output", "")
    client = _get_shield_client(tenant_id)
    result = await client.encrypt(
        data=str(data), algorithm=config.algorithm, key_ref=config.key_ref
    )
    return {"encrypted": result}


async def _shield_decrypt_executor(
    state: dict[str, Any], config: ShieldDecryptConfig
) -> dict[str, Any]:
    """Decrypt data using Shield."""
    token = state.get("__token__")
    tenant_id = (
        token.allowed_tenants[0]
        if token and hasattr(token, "allowed_tenants") and token.allowed_tenants
        else state.get("tenant_id", "default")
    )
    data = state.get("encrypted_data", "")
    client = _get_shield_client(tenant_id)
    result = await client.decrypt(
        data=str(data), algorithm=config.algorithm, key_ref=config.key_ref
    )
    return {"decrypted": result}


# ── Registration ────────────────────────────────────────────────────


def register_shield_tools(registry) -> None:
    """Register all Shield tools into a PlatformToolRegistry."""
    registry.register("shield_scan", _shield_scan_executor, ShieldScanConfig, ["shield:scan"])
    registry.register(
        "shield_evaluate_policy",
        _shield_evaluate_policy_executor,
        ShieldEvaluatePolicyConfig,
        ["shield:policy"],
    )
    registry.register(
        "shield_check_compliance",
        _shield_check_compliance_executor,
        ShieldCheckComplianceConfig,
        ["shield:compliance"],
    )
    registry.register(
        "shield_record_audit",
        _shield_record_audit_executor,
        ShieldRecordAuditConfig,
        ["shield:audit"],
    )
    registry.register(
        "shield_encrypt", _shield_encrypt_executor, ShieldEncryptConfig, ["shield:crypto"]
    )
    registry.register(
        "shield_decrypt", _shield_decrypt_executor, ShieldDecryptConfig, ["shield:crypto"]
    )


__all__ = ["register_shield_tools", "ShieldScanConfig"]
