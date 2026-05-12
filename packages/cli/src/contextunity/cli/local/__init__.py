"""Local platform package — supervisor, service commands, and network utilities."""

from __future__ import annotations

from contextunity.cli.local.env import (
    CORE_AFFECTED_SERVICES,
    GRPC_SERVICE_SPECS,
    MANAGED_SERVICES,
    SERVICE_COLORS,
    SUPPRESSED_PATTERNS,
    VIEW_PORT,
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
    redact_endpoint_for_display,
    setup_cli_logging,
)
from contextunity.cli.local.supervisor import LocalSupervisor

__all__ = [
    "CORE_AFFECTED_SERVICES",
    "GRPC_SERVICE_SPECS",
    "LocalSupervisor",
    "MANAGED_SERVICES",
    "SERVICE_COLORS",
    "SUPPRESSED_PATTERNS",
    "VIEW_PORT",
    "build_service_command",
    "build_service_env",
    "check_endpoint_reachable",
    "redact_endpoint_for_display",
    "setup_cli_logging",
]
