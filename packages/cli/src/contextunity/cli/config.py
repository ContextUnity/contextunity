"""CLI configuration for ContextUnity.

Uses the same ``load_service_config`` factory as services, with
CLI-specific ``fallback_dirs`` for ``contextunity.yml`` discovery.

CLI search chain (when ``CU_CONFIG_DIR`` is not set)::

    CWD/.contextunity/  →  ~/.contextunity/  →  /etc/contextunity/

``CU_CONFIG_DIR`` overrides the chain (shared with services).
``CU_CONTEXTUNITY_CONFIG_FILE`` overrides everything (explicit file).
"""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar

from contextunity.core.config import load_service_config
from contextunity.core.config.models import ServiceConfig
from pydantic import BaseModel, ConfigDict, Field, model_validator

# Singleton for project root
_project_root: Path | None = None

# CLI fallback dirs — searched when CU_CONFIG_DIR is not set.
# Services default to [CWD]; CLI adds user-level config dirs.
CLI_FALLBACK_DIRS: list[Path] = [
    Path.cwd() / ".contextunity",
    Path.home() / ".contextunity",
]


def get_project_root() -> Path:
    """Get the project root directory (where workspace pyproject.toml lives).

    From packages/cli/src/contextunity/cli/config.py:
    - parent.parent.parent.parent.parent.parent.parent = project root
    """
    global _project_root
    if _project_root is None:
        # Navigate from packages/cli/src/contextunity/cli/config.py to project root
        _project_root = Path(__file__).parent.parent.parent.parent.parent.parent.resolve()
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
    mcp_enabled: bool = Field(
        default=False,
        description="When true, ``local up`` also starts Forge MCP (HTTP on mcp_port)",
    )


class CliConfig(ServiceConfig):
    """CLI configuration loaded from ``contextunity.yml``.

    Reads the unified config file and extracts the ``cli:`` section.
    Inherits ``ServiceConfig`` (``extra="ignore"``) so platform fields
    (``redis.enabled``, ``brain_url``, etc.) and other service sections
    (``brain:``, ``router:``, etc.) are accepted but not needed.
    """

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
            fallback_dirs=CLI_FALLBACK_DIRS,
        )
    return _cli_config


def reset_cli_config() -> None:
    """Reset the cached singleton (for tests only)."""
    global _cli_config
    _cli_config = None
