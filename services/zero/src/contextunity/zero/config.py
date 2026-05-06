"""contextunity.zero service configuration.

All config is loaded from environment variables + YAML via ServiceConfig.
No direct os.environ access — use ZeroConfig.
"""

from __future__ import annotations

from contextunity.core.config import ServiceConfig, get_env, load_service_config
from pydantic import Field

__all__ = ["ZeroConfig", "get_config"]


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
    anonymize_outbound: bool = Field(default=True, description="Mask PII before LLM calls")
    restore_inbound: bool = Field(default=True, description="Unmask PII in LLM responses")
    persona_enabled: bool = Field(default=False, description="Enable persona injection")
    default_persona: str = Field(default="neutral", description="Default persona template name")
    session_key_ttl_seconds: int = Field(default=3600, description="Ephemeral AES-256 session key TTL (seconds)")
    audit_enabled: bool = Field(default=True, description="Log anonymization events")


_config: ZeroConfig | None = None


def get_config() -> ZeroConfig:
    """Get or create the singleton ZeroConfig."""
    global _config
    if _config is None:
        extra = {
            "zero_enabled": get_env("CU_ZERO_ENABLED", "false"),
            "anonymize_outbound": get_env("CU_ZERO_ANONYMIZE_OUTBOUND", "true"),
            "restore_inbound": get_env("CU_ZERO_RESTORE_INBOUND", "true"),
            "persona_enabled": get_env("CU_ZERO_PERSONA_ENABLED", "false"),
            "default_persona": get_env("CU_ZERO_DEFAULT_PERSONA", "neutral"),
            "audit_enabled": get_env("CU_ZERO_AUDIT_ENABLED", "true"),
        }
        # Convert string booleans
        for key in ("zero_enabled", "anonymize_outbound", "restore_inbound", "persona_enabled", "audit_enabled"):
            val = extra[key]
            if isinstance(val, str):
                extra[key] = val.lower() in ("true", "1", "yes", "on")

        session_ttl = get_env("CU_ZERO_SESSION_KEY_TTL_SECONDS")
        if session_ttl:
            try:
                extra["session_key_ttl_seconds"] = int(session_ttl)
            except ValueError:
                pass

        _config = load_service_config(ZeroConfig, "zero", extra_env=extra)
    return _config
