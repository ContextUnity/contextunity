"""Workshop configuration — ServiceConfig-based for MCP server."""

from __future__ import annotations

import subprocess  # nosec B404 — used only for git root detection
from pathlib import Path

from contextunity.core.config import ServiceConfig, get_env, load_service_config
from pydantic import Field


def _detect_monorepo_root() -> str:
    """Auto-detect monorepo root via git."""
    try:
        result = subprocess.run(  # nosec B603 B607 — hardcoded git command, no user input
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return str(Path(__file__).resolve().parents[4])


class WorkshopConfig(ServiceConfig):
    """Workshop MCP server configuration.

    Environment variables:
        CU_BRAIN_GRPC_URL: Brain gRPC endpoint (default: localhost:50051)
        MONOREPO_ROOT: Path to ContextUnity monorepo root (auto-detected)
        MCP_PORT: Port for streamable-http mode (default: 8302)
        BRAIN_TENANT: Tenant ID for documentation storage in Brain (default: workshop)
    """

    monorepo_root: str = Field(
        default_factory=_detect_monorepo_root,
        description="Path to ContextUnity monorepo root",
    )
    mcp_port: int = Field(
        default=8302,
        description="Port for streamable-http MCP transport",
    )
    brain_tenant: str = Field(
        default="workshop",
        description="Tenant ID for documentation vectors in Brain",
    )

    @property
    def monorepo_path(self) -> Path:
        """Monorepo root as a Path object."""
        return Path(self.monorepo_root)

    @property
    def services_path(self) -> Path:
        """Path to services/ directory."""
        return self.monorepo_path / "services"

    def get_system_token(self):
        """Create a service identity token for Brain calls."""
        try:
            from contextunity.core.tokens import mint_service_token

            return mint_service_token(
                "contextunity.workshop",
                permissions=("brain:read", "brain:write", "memory:read", "memory:write"),
            )
        except ImportError:
            return None


def _load_workshop_config() -> WorkshopConfig:
    """Load workshop config with env overrides."""
    extra = {}
    if v := get_env("MONOREPO_ROOT"):
        extra["monorepo_root"] = v
    if v := get_env("MCP_PORT"):
        try:
            extra["mcp_port"] = int(v)
        except ValueError:
            pass
    if v := get_env("BRAIN_TENANT"):
        extra["brain_tenant"] = v

    return load_service_config(WorkshopConfig, "workshop", extra_env=extra)


# Singleton — loaded once at import
config = _load_workshop_config()

__all__ = ["WorkshopConfig", "config"]
