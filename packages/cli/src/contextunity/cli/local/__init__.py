"""Local platform package — supervisor, service commands, and network utilities."""

from __future__ import annotations

from contextunity.cli.local.env import (
    FORGE_PORT,
    GRPC_SERVICE_SPECS,
    MANAGED_SERVICES,
    SERVICE_COLORS,
    SUPPRESSED_PATTERNS,
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
    managed_services,
    redact_endpoint_for_display,
    restart_targets_for_change,
    setup_cli_logging,
)
from contextunity.cli.local.supervisor import LocalSupervisor

__all__ = [
    "GRPC_SERVICE_SPECS",
    "LocalSupervisor",
    "MANAGED_SERVICES",
    "SERVICE_COLORS",
    "SUPPRESSED_PATTERNS",
    "FORGE_PORT",
    "build_service_command",
    "build_service_env",
    "check_endpoint_reachable",
    "managed_services",
    "redact_endpoint_for_display",
    "restart_targets_for_change",
    "setup_cli_logging",
]
