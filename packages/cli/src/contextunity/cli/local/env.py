"""Local platform utilities — service commands, env, and network probes."""

from __future__ import annotations

import logging
import os
import socket
import sys
from importlib.util import find_spec
from pathlib import Path
from typing import ClassVar, override
from urllib.parse import urlsplit, urlunsplit
from weakref import WeakKeyDictionary

from rich.console import Console

console = Console()


# Services managed by the local supervisor / TUI (subprocess restart scope).
MANAGED_SERVICES = ["router", "brain", "worker", "forge"]

# Single source of truth for subprocess module + gRPC ports.
# (Services themselves still bind fixed ports internally; this keeps CLI/TUI behavior/logs consistent.)
GRPC_SERVICE_SPECS: dict[str, tuple[str, int]] = {
    "router": ("contextunity.cli.local.service_process", 50050),
    "brain": ("contextunity.cli.local.service_process", 50051),
    "worker": ("contextunity.cli.local.service_process", 50052),
}

FORGE_PORT = 8300
FORGE_JOBS_WORKER_NAME = "forge-jobs-worker"
FORGE_JOBS_WORKER_COMMAND = [
    sys.executable,
    "-m",
    "contextunity.cli.local.forge_jobs_worker",
]
# Deprecated source-compatibility aliases; both identify the canonical generic worker.
FORGE_DOCS_WORKER_NAME = FORGE_JOBS_WORKER_NAME
FORGE_DOCS_WORKER_COMMAND = FORGE_JOBS_WORKER_COMMAND

# Per-service log colors (Rich markup)
SERVICE_COLORS: dict[str, str] = {
    "router": "cyan",
    "brain": "magenta",
    "worker": "yellow",
    "forge": "green",
}


def is_forge_available() -> bool:
    return find_spec("contextunity.forge") is not None


def managed_services() -> tuple[str, ...]:
    if is_forge_available():
        return tuple(MANAGED_SERVICES)
    return tuple(service for service in MANAGED_SERVICES if service != "forge")


def restart_targets_for_change(service: str, managed: tuple[str, ...]) -> tuple[str, ...]:
    """Map file-watcher tokens to subprocess names that should restart.

    ``"core"`` means ``packages/core`` changed — restart every managed service.
    Any other token is a single service name (``router``, ``brain``, …).
    """
    if service == "core":
        return managed
    if service in managed:
        return (service,)
    return ()


# Lines containing these substrings are suppressed from output
SUPPRESSED_PATTERNS: tuple[str, ...] = ()


# ── Service commands ──────────────────────────────────────────────


def build_service_command(name: str) -> tuple[list[str], str | None]:
    """Return (cmd, cwd) for launching a managed service as a subprocess.

    Single source of truth for every service launch command.
    Used by the foreground LocalSupervisor.
    """
    if name == "forge":
        forge_cwd = Path.cwd() / "services" / "forge"
        cwd = str(forge_cwd) if forge_cwd.exists() else None
        return [sys.executable, "-m", "contextunity.cli.local.forge_process"], cwd
    if name == "forge-mcp":
        forge_cwd = Path.cwd() / "services" / "forge"
        cwd = str(forge_cwd) if forge_cwd.exists() else None
        return [
            sys.executable,
            "-m",
            "contextunity.cli.local.forge_process",
            "mcp",
            "--http",
        ], cwd
    if name == FORGE_JOBS_WORKER_NAME:
        return list(FORGE_JOBS_WORKER_COMMAND), None

    module = GRPC_SERVICE_SPECS[name][0]
    return [sys.executable, "-m", module, name], None


def build_service_env() -> dict[str, str]:
    """Build canonical subprocess environment for managed services.

    Single source of truth for the foreground LocalSupervisor.
    """
    from contextunity.cli.local.runtime_env import build_runtime_env_overrides

    env = os.environ.copy()
    env.update(build_runtime_env_overrides())
    env["CU_EMBEDDED"] = "0"
    return env


# ── Network probes ────────────────────────────────────────────────


def _parse_host_port(endpoint: str) -> tuple[str, int] | None:
    """Parse ``host:port`` endpoint into tuple."""
    raw = endpoint.strip()
    if not raw or ":" not in raw:
        return None
    host, port_s = raw.rsplit(":", 1)
    host = host.strip()
    if not host:
        return None
    try:
        port = int(port_s)
    except ValueError:
        return None
    if not (1 <= port <= 65535):
        return None
    return host, port


def check_endpoint_reachable(endpoint: str, *, timeout_s: float = 0.8) -> tuple[bool, str]:
    """Best-effort TCP reachability probe for external service endpoint."""
    parsed = _parse_host_port(endpoint)
    if not parsed:
        return False, "invalid endpoint format (expected host:port)"
    host, port = parsed
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True, "reachable"
    except OSError as exc:
        return False, str(exc)


def redact_endpoint_for_display(endpoint: str) -> str:
    """Redact credentials from endpoint-like values while preserving host:port."""
    value = endpoint.strip()
    if not value:
        return value

    # URL form: scheme://user:pass@host:port/path?query
    if "://" in value:
        try:
            parts = urlsplit(value)
            netloc = parts.netloc
            if "@" in netloc:
                _userinfo, hostport = netloc.rsplit("@", 1)
                netloc = f"***@{hostport}"
            query = "***" if parts.query else ""
            fragment = "***" if parts.fragment else ""
            return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))
        except Exception:
            return "***"

    # host-style with embedded credentials: user:pass@host:port
    if "@" in value:
        _userinfo, hostport = value.rsplit("@", 1)
        return f"***@{hostport}"

    return value


# ── Logging setup ─────────────────────────────────────────────────


_CLI_COLORED_HANDLERS: WeakKeyDictionary[logging.Handler, bool] = WeakKeyDictionary()


def setup_cli_logging() -> None:
    """Configure colored CLI logs once per process."""
    from contextunity.core.logging import ContextUnitFormatter, setup_logging

    setup_logging(json_format=False, redact_secrets=True)

    class CLIColoredFormatter(ContextUnitFormatter):
        _SVC_NAMES: ClassVar[tuple[str, ...]] = ("router", "brain", "worker", "shield", "forge")
        COLORS: ClassVar[dict[str, str]] = {
            "router": "\033[94m",  # blue
            "brain": "\033[95m",  # magenta
            "worker": "\033[92m",  # green
            "shield": "\033[91m",  # red
            "forge": "\033[93m",  # yellow
        }
        RESET: ClassVar[str] = "\033[0m"

        @override
        def format(self, record: logging.LogRecord) -> str:
            msg = super().format(record)
            if self.json_format:
                return msg

            svc = "core"
            for name in self._SVC_NAMES:
                if name in record.name:
                    svc = name
                    break

            color = self.COLORS.get(svc, "\033[97m")
            return f"{color}[{svc}]{self.RESET} {msg}"

    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not isinstance(handler, logging.StreamHandler):
            continue
        if handler in _CLI_COLORED_HANDLERS:
            continue
        old_fmt = handler.formatter
        include_trace_id = True
        json_format = False
        redact_secrets = True
        if isinstance(old_fmt, ContextUnitFormatter):
            include_trace_id = old_fmt.include_trace_id
            json_format = old_fmt.json_format
            redact_secrets = old_fmt.redact_secrets
        new_fmt = CLIColoredFormatter(
            include_trace_id=include_trace_id,
            json_format=json_format,
            redact_secrets=redact_secrets,
        )
        handler.setFormatter(new_fmt)
        _CLI_COLORED_HANDLERS[handler] = True
