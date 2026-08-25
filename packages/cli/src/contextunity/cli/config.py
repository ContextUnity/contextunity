"""CLI configuration for ContextUnity.

Uses the same ``load_service_config`` factory as services, with
CLI-specific ``fallback_dirs`` for ``contextunity.yml`` discovery.

CLI search chain (when ``CU_CONFIG_DIR`` is not set)::

    CWD/.contextunity/  →  ~/.contextunity/  →  /etc/contextunity/

``CU_CONFIG_DIR`` overrides the chain (shared with services).
``CU_CONTEXTUNITY_CONFIG_FILE`` overrides everything (explicit file).
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import ClassVar

from contextunity.core.config import default_operator_fallback_dirs, load_service_config
from contextunity.core.config.models import ServiceConfig
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Singleton for project root
_project_root: Path | None = None


def _default_mcp_runtime_base_dir() -> Path:
    """Use one user-stable base regardless of the MCP client's environment."""
    # Codex and Grok may have different or missing XDG_RUNTIME_DIR values while
    # sharing one uid and local MCP Brain. The lease directory itself is
    # ownership-checked and chmodded to 0700, so the system temp root keeps the
    # manifest discoverable without weakening its private boundary.
    return Path(tempfile.gettempdir())


# CLI fallback dirs — searched when CU_CONFIG_DIR is not set.
# Services default to [CWD]; CLI adds user-level config dirs.
# CLI fallback dirs — searched when CU_CONFIG_DIR is not set (cwd evaluated per call).
def cli_fallback_dirs() -> list[Path]:
    return list(default_operator_fallback_dirs())


CLI_FALLBACK_DIRS = cli_fallback_dirs  # callable kept for tests importing the name


def get_project_root() -> Path:
    """Monorepo root (``pyproject.toml`` + ``services/``), from cwd or package path."""
    global _project_root
    if _project_root is not None:
        return _project_root

    def _is_monorepo_root(path: Path) -> bool:
        return (path / "pyproject.toml").is_file() and (path / "services").is_dir()

    for start in (Path.cwd(), Path(__file__).resolve()):
        base = start if start.is_dir() else start.parent
        for candidate in (base, *base.parents):
            if _is_monorepo_root(candidate):
                _project_root = candidate.resolve()
                return _project_root

    _project_root = Path(__file__).resolve().parents[5]
    return _project_root


# ── CLI Config Model ────────────────────────────────────────────────


class TuiSection(BaseModel):
    """TUI-specific settings from ``contextunity.yml → cli.tui:`` section."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    max_log_lines: int = Field(
        default=1000,
        description=(
            "Maximum number of log lines kept per service tab (ring buffer). "
            "Older lines are evicted when the limit is reached."
        ),
        ge=100,
        le=50000,
    )


class CliSection(BaseModel):
    """CLI-specific settings from ``contextunity.yml → cli:`` section."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    default_target: str = Field(
        default="local",
        description="Default deployment target for 'contextunity up'",
    )
    tui: TuiSection = Field(default_factory=TuiSection)


class ExternalServiceSection(BaseModel):
    """Optional external service connectivity for local CLI runtime."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    enabled: bool = Field(
        default=False,
        description="Must be explicit: only when ``true`` is the CLI allowed to inject this endpoint.",
    )
    url: str = Field(
        default="",
        description="gRPC URL (host:port). Required (non-empty) when ``enabled`` is ``true``.",
    )

    @model_validator(mode="after")
    def _require_url_when_enabled(self) -> ExternalServiceSection:
        if self.enabled and not self.url.strip():
            raise ValueError("external service integration: enabled=true requires a non-empty url (host:port)")
        return self


class ForgeSection(BaseModel):
    """ContextForge local runtime options from ``contextunity.yml → forge:``."""

    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")

    http_port: int = Field(default=8300, ge=1, le=65535, description="Starlette dashboard port")
    mcp_port: int = Field(default=8301, ge=1, le=65535, description="FastMCP HTTP port")
    mcp_brain_port: int = Field(
        default=50151,
        ge=1,
        le=65535,
        description="Dedicated loopback Brain port for local MCP launchers",
    )
    mcp_brain_read_deadline_ms: int = Field(
        default=30_000,
        ge=1_000,
        le=120_000,
        description="Server read deadline for cold local-vector MCP queries",
    )
    mcp_capacity_global: int = Field(
        default=12,
        ge=1,
        le=64,
        description="Aggregate cross-process Forge MCP in-flight call limit",
    )
    mcp_capacity_heavy: int = Field(
        default=2,
        ge=1,
        description="Cross-process Forge MCP heavy-tool in-flight call limit",
    )
    mcp_capacity_long_poll: int = Field(
        default=4,
        ge=1,
        description="Cross-process Forge MCP long-poll in-flight call limit",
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
    mcp_runtime_base_dir: Path = Field(
        default_factory=_default_mcp_runtime_base_dir,
        description="Base directory for cross-process local MCP runtime state",
    )
    mcp_brain_sqlite_path: Path | None = Field(
        default=None,
        description="Explicit isolated SQLite authority for dedicated local MCP Brain",
    )

    @field_validator("mcp_runtime_base_dir", "mcp_brain_sqlite_path", mode="before")
    @classmethod
    def _normalize_mcp_runtime_base_dir(cls, value: object) -> Path | None:
        if isinstance(value, Path):
            path = value
        elif isinstance(value, str) and value.strip():
            path = Path(value.strip())
        elif value is None:
            return None
        else:
            raise ValueError("Forge runtime paths must be filesystem paths")
        if not path.is_absolute():
            raise ValueError("Forge runtime paths must be absolute filesystem paths")
        return path.expanduser().absolute()

    @model_validator(mode="after")
    def _validate_mcp_capacity_classes(self) -> ForgeSection:
        if self.mcp_capacity_heavy > self.mcp_capacity_global:
            raise ValueError("forge.mcp_capacity_heavy must not exceed forge.mcp_capacity_global")
        if self.mcp_capacity_long_poll > self.mcp_capacity_global:
            raise ValueError("forge.mcp_capacity_long_poll must not exceed forge.mcp_capacity_global")
        if self.code_map_refresh_max_delay_ms < self.code_map_refresh_quiet_delay_ms:
            raise ValueError("forge.code_map_refresh_max_delay_ms must not be less than quiet delay")
        return self

    @property
    def mcp_brain_runtime_dir(self) -> Path:
        """Return the per-user directory for local MCP Brain leases."""
        if sys.platform != "linux":
            raise RuntimeError("The local MCP Brain lease runtime is supported only on Linux")
        return self.mcp_runtime_base_dir / f"contextunity-{os.getuid()}"


class CliConfig(ServiceConfig):
    """CLI configuration loaded from ``contextunity.yml``.

    Reads the unified config file and extracts the ``cli:`` section.
    Inherits ``ServiceConfig`` (``extra="ignore"``) so platform fields
    (``redis.enabled``, ``brain_url``, etc.) and other service sections
    (``brain:``, ``router:``, etc.) are accepted but not needed.
    """

    project_id: str = Field(
        default="contextunity",
        description="Shield/HMAC project id for operator auth mint",
    )
    cli: CliSection = Field(default_factory=CliSection)
    forge: ForgeSection = Field(default_factory=ForgeSection)
    shield: ExternalServiceSection = Field(default_factory=ExternalServiceSection)


# ── Singleton ───────────────────────────────────────────────────────

_cli_config: CliConfig | None = None


def get_cli_config() -> CliConfig:
    """Get the cached CliConfig singleton, creating on first call."""
    global _cli_config
    if _cli_config is None:
        _cli_config = load_service_config(
            CliConfig,
            "contextunity",
            env_mappings={
                "CU_FORGE_MCP_BRAIN_PORT": "forge.mcp_brain_port",
                "CU_FORGE_MCP_BRAIN_READ_DEADLINE_MS": "forge.mcp_brain_read_deadline_ms",
                "CU_FORGE_MCP_CAPACITY_GLOBAL": "forge.mcp_capacity_global",
                "CU_FORGE_MCP_CAPACITY_HEAVY": "forge.mcp_capacity_heavy",
                "CU_FORGE_MCP_CAPACITY_LONG_POLL": "forge.mcp_capacity_long_poll",
                "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": ("forge.code_map_refresh_quiet_delay_ms"),
                "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": ("forge.code_map_refresh_max_delay_ms"),
                "CU_FORGE_JOBS_IDLE_POLL_MS": "forge.jobs_idle_poll_ms",
                "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": ("forge.code_map_cache_reuse_enabled"),
                "CU_FORGE_MCP_RUNTIME_BASE_DIR": "forge.mcp_runtime_base_dir",
                "CU_BRAIN_SQLITE_PATH": "forge.mcp_brain_sqlite_path",
            },
            fallback_dirs=cli_fallback_dirs(),
        )
    return _cli_config


def reset_cli_config() -> None:
    """Reset the cached singleton (for tests only)."""
    global _cli_config
    _cli_config = None
