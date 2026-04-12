"""contextunity.zero service configuration.

All config is loaded from environment variables via pydantic-settings.
No direct os.environ access — use ZeroConfig.
"""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings

__all__ = ["ZeroConfig", "get_config"]


class ZeroConfig(BaseSettings):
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

    model_config = {"env_prefix": "CU_ZERO_"}

    enabled: bool = Field(default=False, description="Enable contextunity.zero privacy proxy")
    log_level: str = Field(default="INFO")
    anonymize_outbound: bool = Field(default=True, description="Mask PII before LLM calls")
    restore_inbound: bool = Field(default=True, description="Unmask PII in LLM responses")
    persona_enabled: bool = Field(default=False, description="Enable persona injection")
    default_persona: str = Field(default="neutral", description="Default persona template name")
    session_key_ttl_seconds: int = Field(default=3600, description="Ephemeral AES-256 session key TTL (seconds)")
    audit_enabled: bool = Field(default=True, description="Log anonymization events")
    grpc_reuse_port: bool = Field(default=True, description="Enable SO_REUSEPORT for gRPC")


_config: ZeroConfig | None = None


def get_config() -> ZeroConfig:
    """Get or create the singleton ZeroConfig."""
    global _config
    if _config is None:
        _config = ZeroConfig()
    return _config
