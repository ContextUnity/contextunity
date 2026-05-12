"""contextunity.zero service configuration.

All config is loaded from environment variables + YAML via ServiceConfig.
No direct os.environ access — use ZeroConfig.
"""

from __future__ import annotations

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    get_bool_env,
    get_env,
    load_service_config,
)
from pydantic import Field


class ZeroConfig(ServiceConfig):
    """Top-level contextunity.zero configuration.

    Attributes:
        enabled: Global on/off switch for the privacy proxy.
        log_level: Logging level.
        anonymize_outbound: If True, mask PII before sending to LLM providers.
        restore_inbound: If True, unmask PII in LLM responses.
        persona_enabled: If True, inject persona layer into prompts.
        default_persona: Name of the default persona template.
        session_key_ttl_seconds: Time-to-live for ephemeral AES-256 session keys (seconds).
        audit_enabled: If True, log anonymization events (without PII).
    """

    zero_enabled: bool = Field(default=False, description="Enable contextunity.zero privacy proxy")
    port: int = 50053
    anonymize_outbound: bool = Field(default=True, description="Mask PII before LLM calls")
    restore_inbound: bool = Field(default=True, description="Unmask PII in LLM responses")
    persona_enabled: bool = Field(default=False, description="Enable persona injection")
    default_persona: str = Field(default="neutral", description="Default persona template name")
    session_key_ttl_seconds: int = Field(default=3600, description="Ephemeral AES-256 session key TTL (seconds)")
    audit_enabled: bool = Field(default=True, description="Log anonymization events")


def load_config(config_path: str | None = None) -> ZeroConfig:
    """Load zero config through the unified config loader."""
    extra = {}
    if (v := get_bool_env("CU_ZERO_ENABLED")) is not None:
        extra["zero_enabled"] = v
    if (v := get_bool_env("CU_ZERO_ANONYMIZE_OUTBOUND")) is not None:
        extra["anonymize_outbound"] = v
    if (v := get_bool_env("CU_ZERO_RESTORE_INBOUND")) is not None:
        extra["restore_inbound"] = v
    if (v := get_bool_env("CU_ZERO_PERSONA_ENABLED")) is not None:
        extra["persona_enabled"] = v
    if v := get_env("CU_ZERO_DEFAULT_PERSONA"):
        extra["default_persona"] = v
    if (v := get_bool_env("CU_ZERO_AUDIT_ENABLED")) is not None:
        extra["audit_enabled"] = v
    if v := get_env("CU_ZERO_SESSION_KEY_TTL_SECONDS"):
        extra["session_key_ttl_seconds"] = v

    return load_service_config(ZeroConfig, "zero", extra_env=extra, config_path=config_path)


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
reset_config = _registry.reset

__all__ = ["ZeroConfig", "get_config", "load_config", "reset_config"]
