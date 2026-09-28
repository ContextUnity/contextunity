"""Forge service configuration."""

from __future__ import annotations

import os
import subprocess  # nosec B404 — used only for git root detection
import tempfile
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
from pydantic import ConfigDict, Field, field_validator, model_validator

FORGE_PROJECT_ID: str = "contextforge"


def _default_local_evidence_cache_root() -> str:
    """Resolve the XDG cache parent for disposable local checkout evidence."""
    xdg_cache = (get_env("XDG_CACHE_HOME") or "").strip()
    return str(Path(xdg_cache) if xdg_cache else Path.home() / ".cache")


def _default_mcp_runtime_dir() -> str:
    """Resolve the stable per-user local MCP runtime namespace."""
    return str(Path(tempfile.gettempdir()) / f"contextunity-{os.getuid()}")


def _detect_monorepo_root() -> str:
    """Auto-detect monorepo root via git."""
    try:
        result = subprocess.run(  # nosec B603 B607 — hardcoded git cmd, no user input
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            check=True,
        )
        return result.stdout.strip().decode()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return str(Path(__file__).resolve().parents[5])


class ForgeConfig(ServiceConfig):
    """ContextForge service configuration.

    Environment variables:
        CU_FORGE_BOOTSTRAP_BEARER: operator token for Forge background clients;
            never an HTTP browser-session credential (CLI sets it on `local up`)
        CU_BRAIN_GRPC_URL: Brain gRPC endpoint
        MCP_PORT: MCP streamable-http port (default 8301)
        FORGE_BRAIN_TENANT: Brain tenant for Lab doc index (default _doc)
        MONOREPO_ROOT: Path to ContextUnity monorepo root (auto-detected)
        FORGE_WORKSPACE_ROOT: Parent workspace used to resolve documentation roots
        FORGE_DOC_ROOTS: Comma-separated ContextUnity-monorepo Markdown roots
        FORGE_LIBRARIAN_MAX_FILE_BYTES: Maximum source document size (default 2 MiB)
        FORGE_WORKSPACE_TOOLS_ENABLED: enable trusted stdio checkout tools (default true)
        FORGE_WORKSPACE_CACHE_ROOT: XDG cache parent for workspace jobs/evidence
        FORGE_LOCAL_EVIDENCE_*: deprecated compatibility aliases for the two fields above
        FORGE_SESSION_SECRET: optional Starlette cookie signing key (dev default built-in)
    """

    model_config: ClassVar[ConfigDict] = ConfigDict(use_enum_values=True, extra="forbid")

    project_id: str = Field(
        default=FORGE_PROJECT_ID,
        description="Shield project id (contextforge)",
    )
    http_port: int = Field(default=8300, description="Starlette HTTP port")
    mcp_port: int = Field(default=8301, description="Unified MCP port")
    brain_tenant: str = Field(
        default="_doc",
        description="Canonical documentation tenant for Lab doc index (Phase 0 Decision #1)",
    )
    monorepo_root: str = Field(
        default_factory=_detect_monorepo_root,
        description="Path to ContextUnity monorepo root",
    )
    workspace_root: str = Field(
        default="",
        description="Workspace root for bounded documentation source resolution",
    )
    librarian_roots: tuple[str, ...] = Field(
        default=(),
        description="ContextUnity-monorepo files/directories scanned by Forge docs ingestion",
    )
    librarian_max_file_bytes: int = Field(
        default=2 * 1024 * 1024,
        ge=1,
        description="Maximum documentation source size accepted by Forge docs ingestion",
    )
    data_dir: str = Field(
        default_factory=lambda: str(Path.home() / ".contextunity" / "forge"),
        description="Runtime data directory (Agent SQLite store, grid prefs)",
    )
    local_evidence_enabled: bool = Field(
        default=True,
        description="Enable local checkout tools on the trusted stdio MCP instance only",
    )
    local_evidence_cache_root: str = Field(
        default_factory=_default_local_evidence_cache_root,
        description="XDG cache parent for disposable Code Map and checkpoint receipts",
    )
    mcp_runtime_dir: str = Field(
        default_factory=_default_mcp_runtime_dir,
        min_length=1,
        description="Per-user runtime directory containing cross-process MCP admission slots",
    )
    mcp_capacity_global: int = Field(
        default=12,
        ge=1,
        le=64,
        description="Maximum aggregate in-flight Forge MCP tool calls",
    )
    mcp_capacity_heavy: int = Field(
        default=5,
        ge=1,
        le=64,
        description="Maximum in-flight subprocess or static-proof MCP tool calls",
    )
    mcp_capacity_long_poll: int = Field(
        default=4,
        ge=1,
        le=64,
        description="Maximum in-flight workspace event long-polls",
    )
    code_map_refresh_quiet_delay_ms: int = Field(
        default=300,
        ge=0,
        le=5000,
        description="Code Map normal-refresh durable debounce quiet delay",
    )
    code_map_refresh_max_delay_ms: int = Field(
        default=2000,
        ge=0,
        le=30000,
        description="Code Map normal-refresh durable debounce maximum delay",
    )
    jobs_idle_poll_ms: int = Field(
        default=100,
        ge=50,
        le=5000,
        description="Forge durable-job worker idle poll interval",
    )
    code_map_cache_reuse_enabled: bool = Field(
        default=False,
        description="Enable admitted Code Map extraction-cache reuse",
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
    def workspace_tools_enabled(self) -> bool:
        """Canonical gate for trusted stdio-only workspace tools."""
        return self.local_evidence_enabled

    @property
    def workspace_cache_root(self) -> str:
        """Canonical cache root for workspace jobs and derived evidence."""
        return self.local_evidence_cache_root

    @field_validator("mcp_runtime_dir", mode="before")
    @classmethod
    def _normalize_mcp_runtime_dir(cls, value: object) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("mcp_runtime_dir must be a non-empty filesystem path")
        path = Path(value.strip())
        if not path.is_absolute():
            raise ValueError("mcp_runtime_dir must be an absolute filesystem path")
        return str(path)

    @model_validator(mode="after")
    def _validate_mcp_capacity_classes(self) -> ForgeConfig:
        if self.mcp_capacity_heavy > self.mcp_capacity_global:
            raise ValueError("mcp_capacity_heavy must not exceed mcp_capacity_global")
        if self.mcp_capacity_long_poll > self.mcp_capacity_global:
            raise ValueError("mcp_capacity_long_poll must not exceed mcp_capacity_global")
        if self.code_map_refresh_max_delay_ms < self.code_map_refresh_quiet_delay_ms:
            raise ValueError("code_map_refresh_max_delay_ms must not be less than quiet delay")
        return self

    @property
    def session_signing_key(self) -> str:
        """Secret key for Starlette SessionMiddleware."""
        if self.session_secret.strip():
            return self.session_secret.strip()
        return "forge-dev-session"

    @property
    def monorepo_path(self) -> Path:
        """Monorepo root as a Path object."""
        return Path(self.monorepo_root)

    @property
    def workspace_path(self) -> Path:
        """Return the configured workspace root or the monorepo parent."""
        if self.workspace_root.strip():
            return Path(self.workspace_root)
        return self.monorepo_path.parent

    @property
    def data_path(self) -> Path:
        """Runtime data directory as a Path (created on access)."""
        p = Path(self.data_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p


def load_config(config_path: str | None = None) -> ForgeConfig:
    """Load forge config through the unified config loader."""
    extra: JsonDict = {}
    if v := get_env("MCP_PORT"):
        extra["mcp_port"] = v
    if v := get_env("FORGE_BRAIN_TENANT"):
        extra["brain_tenant"] = v
    if v := get_env("FORGE_PROJECT_ID"):
        extra["project_id"] = v
    if v := get_env("MONOREPO_ROOT"):
        extra["monorepo_root"] = v
    if v := get_env("FORGE_WORKSPACE_ROOT"):
        extra["workspace_root"] = v
    if v := get_env("FORGE_DOC_ROOTS"):
        extra["librarian_roots"] = [part.strip() for part in v.split(",") if part.strip()]
    if v := get_env("FORGE_LIBRARIAN_MAX_FILE_BYTES"):
        extra["librarian_max_file_bytes"] = v
    if v := get_env("FORGE_DATA_DIR"):
        extra["data_dir"] = v
    if v := get_env("FORGE_WORKSPACE_TOOLS_ENABLED") or get_env("FORGE_LOCAL_EVIDENCE_ENABLED"):
        extra["local_evidence_enabled"] = v
    if v := get_env("FORGE_WORKSPACE_CACHE_ROOT") or get_env("FORGE_LOCAL_EVIDENCE_CACHE_ROOT"):
        extra["local_evidence_cache_root"] = v
    if v := get_env("FORGE_SESSION_SECRET"):
        extra["session_secret"] = v
    if v := get_env("CU_FORGE_MCP_RUNTIME_DIR"):
        extra["mcp_runtime_dir"] = v.strip()
    if v := get_env("CU_FORGE_MCP_CAPACITY_GLOBAL"):
        extra["mcp_capacity_global"] = v
    if v := get_env("CU_FORGE_MCP_CAPACITY_HEAVY"):
        extra["mcp_capacity_heavy"] = v
    if v := get_env("CU_FORGE_MCP_CAPACITY_LONG_POLL"):
        extra["mcp_capacity_long_poll"] = v
    if v := get_env("CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS"):
        extra["code_map_refresh_quiet_delay_ms"] = v
    if v := get_env("CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS"):
        extra["code_map_refresh_max_delay_ms"] = v
    if v := get_env("CU_FORGE_JOBS_IDLE_POLL_MS"):
        extra["jobs_idle_poll_ms"] = v
    if v := get_env("CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED"):
        extra["code_map_cache_reuse_enabled"] = v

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
