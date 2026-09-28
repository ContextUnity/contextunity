"""Forge service configuration."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    get_env,
    load_service_config,
)
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.types import JsonDict
from pydantic import ConfigDict, Field

FORGE_PROJECT_ID: str = "contextforge"


class ForgeConfig(ServiceConfig):
    """ContextForge service configuration.

    Environment variables:
        CU_FORGE_BOOTSTRAP_BEARER: operator token for Forge background clients;
            never an HTTP browser-session credential (CLI sets it on `local up`)
        CU_BRAIN_GRPC_URL: Brain gRPC endpoint
        FORGE_SESSION_SECRET: optional Starlette cookie signing key (dev default built-in)
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    project_id: str = Field(
        default=FORGE_PROJECT_ID,
        description="Shield project id (contextforge)",
    )
    http_port: int = Field(default=8300, description="Starlette HTTP port")
    data_dir: str = Field(
        default_factory=lambda: str(Path.home() / ".contextunity" / "forge"),
        description="Runtime data directory (Agent SQLite store, grid prefs)",
    )
    dashboard_password: str = Field(
        default="",
        description="Deprecated — ignored. Use CU_FORGE_BOOTSTRAP_BEARER.",
    )
    session_secret: str = Field(
        default="",
        description="Optional override for Starlette session cookies (production).",
    )

    @property
    def session_signing_key(self) -> str:
        """Secret key for Starlette SessionMiddleware."""
        if self.session_secret.strip():
            return self.session_secret.strip()
        return "forge-dev-session"

    @property
    def data_path(self) -> Path:
        """Runtime data directory as a Path (created on access)."""
        p = Path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


def load_config(config_path: str | None = None) -> ForgeConfig:
    """Load forge config through the unified config loader."""
    extra: JsonDict = {}
    if v := get_env("FORGE_PROJECT_ID"):
        extra["project_id"] = v
    if v := get_env("FORGE_DATA_DIR"):
        extra["data_dir"] = v
    if v := get_env("FORGE_SESSION_SECRET"):
        extra["session_secret"] = v

    return load_service_config(
        ForgeConfig,
        "forge",
        extra_env=extra,
        config_path=config_path,
    )


def validate_http_runtime_security(host: str, config: ForgeConfig) -> None:
    """Fail closed for network-exposed Forge HTTP startup."""
    if is_loopback_host(host):
        return
    if not config.session_secret.strip():
        raise ConfigurationError(
            message=(
                "FORGE_SESSION_SECRET is required when Forge HTTP binds a non-loopback host. "
                "Bind FORGE_HTTP_HOST=127.0.0.1 for local development."
            ),
            code="CONFIGURATION_ERROR",
        )
    if (get_env("CU_FORGE_BOOTSTRAP_BEARER") or "").strip():
        raise ConfigurationError(
            message=(
                "CU_FORGE_BOOTSTRAP_BEARER is loopback/local-only and cannot be used with "
                "a non-loopback Forge HTTP bind. Use browser login/callback or bind 127.0.0.1."
            ),
            code="CONFIGURATION_ERROR",
        )


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
set_config = _registry.set
reset_config = _registry.reset

__all__ = [
    "ForgeConfig",
    "get_config",
    "load_config",
    "reset_config",
    "set_config",
    "validate_http_runtime_security",
]
