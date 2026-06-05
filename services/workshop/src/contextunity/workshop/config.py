"""Workshop configuration — ServiceConfig-based for MCP server."""

from __future__ import annotations

import subprocess  # nosec B404 — used only for git root detection
from pathlib import Path

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    get_env,
    load_service_config,
)
from contextunity.core.types import JsonDict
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
            from contextunity.core.permissions import Permissions
            from contextunity.core.tokens import mint_service_token

            return mint_service_token(
                "contextunity.workshop",
                permissions=(
                    Permissions.BRAIN_READ,
                    Permissions.BRAIN_WRITE,
                    Permissions.MEMORY_READ,
                    Permissions.MEMORY_WRITE,
                ),
                allowed_tenants=(self.brain_tenant,),
            )
        except ImportError:
            return None


def load_config(config_path: str | None = None) -> WorkshopConfig:
    """Load workshop config through the unified config loader."""
    extra: JsonDict = {}
    if v := get_env("MONOREPO_ROOT"):
        extra["monorepo_root"] = v
    if v := get_env("MCP_PORT"):
        extra["mcp_port"] = v
    if v := get_env("BRAIN_TENANT"):
        extra["brain_tenant"] = v

    return load_service_config(
        WorkshopConfig,
        "workshop",
        extra_env=extra,
        config_path=config_path,
    )


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
reset_config = _registry.reset


# Backward compatibility — `from contextunity.workshop.config import config`
def __getattr__(name: str) -> WorkshopConfig:
    if name == "config":
        return get_config()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["WorkshopConfig", "get_config", "load_config", "reset_config"]
