"""Workshop configuration — Pydantic settings for MCP server."""

from __future__ import annotations

import subprocess  # nosec B404 — used only for git root detection
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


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


class WorkshopConfig(BaseSettings):
    """Workshop MCP server configuration.

    Environment variables:
        CU_BRAIN_GRPC_URL: Brain gRPC endpoint (default: localhost:50051)
        MONOREPO_ROOT: Path to ContextUnity monorepo root (auto-detected)
        MCP_PORT: Port for streamable-http mode (default: 8302)
        BRAIN_TENANT: Tenant ID for documentation storage in Brain (default: workshop)
    """

    context_brain_url: str = Field(
        default="localhost:50051",
        alias="CU_BRAIN_GRPC_URL",
        description="Brain gRPC endpoint",
    )
    monorepo_root: str = Field(
        default_factory=_detect_monorepo_root,
        alias="MONOREPO_ROOT",
        description="Path to ContextUnity monorepo root",
    )
    mcp_port: int = Field(
        default=8302,
        alias="MCP_PORT",
        description="Port for streamable-http MCP transport",
    )
    brain_tenant: str = Field(
        default="workshop",
        alias="BRAIN_TENANT",
        description="Tenant ID for documentation vectors in Brain",
    )

    model_config = {"env_prefix": "", "case_sensitive": True, "extra": "ignore"}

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


# Singleton — loaded once at import
config = WorkshopConfig()

__all__ = ["WorkshopConfig", "config"]
