"""Managed local MCP Brain process lifecycle primitives."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from contextunity.cli.local import mcp_brain_runtime_files as _runtime_files
from contextunity.cli.local.env import build_service_env, check_endpoint_reachable
from contextunity.cli.local.mcp_brain_contract import Process
from contextunity.cli.local.mcp_brain_state import process_identity
from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides
from contextunity.core.logging import redact_secrets

_STARTUP_TIMEOUT_SECONDS = 20.0
_RESERVED_WORKSPACE_ENV = frozenset({"MONOREPO_ROOT", "FORGE_WORKSPACE_ROOT"})
_PROCESS_GROUP_TERMINATE_GRACE_SECONDS = 5.0
_PROCESS_GROUP_KILL_GRACE_SECONDS = 2.0
_PROCESS_GROUP_PROBE_INTERVAL_SECONDS = 0.05
_STARTUP_DIAGNOSTIC_MAX_BYTES = 4 * 1024
_STARTUP_DIAGNOSTIC_MAX_CHARS = 1_024


def validate_brain_env_overrides(env_overrides: dict[str, str] | None) -> None:
    """Keep caller-controlled Brain settings from replacing validated containment roots."""
    if env_overrides is None:
        return
    reserved = sorted(_RESERVED_WORKSPACE_ENV.intersection(env_overrides))
    if reserved:
        raise RuntimeError(f"Local MCP Brain overrides cannot set {', '.join(reserved)}")


def start_brain(
    log_path: Path,
    *,
    workspace_root: Path,
    env_overrides: dict[str, str] | None = None,
) -> Process:
    validate_brain_env_overrides(env_overrides)
    command = [sys.executable, "-m", "contextunity.cli.local.service_process", "brain"]
    _runtime_files.ensure_secure_runtime_dir(log_path.parent)
    descriptor = _runtime_files.open_secure_fd(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND)
    with os.fdopen(descriptor, "ab") as log:
        environment_overrides = build_mcp_runtime_env_overrides(workspace_root=workspace_root)
        if env_overrides is not None:
            environment_overrides.update(env_overrides)
        environment = build_service_env(env_overrides=environment_overrides)
        return subprocess.Popen(
            command,
            cwd=str(workspace_root),
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )


def _startup_diagnostic(log_path: Path) -> str:
    """Return a bounded, redacted tail from the private child startup log."""
    try:
        descriptor = _runtime_files.open_secure_fd(log_path, os.O_RDONLY)
    except (OSError, RuntimeError):
        return "unavailable"
    try:
        end = os.lseek(descriptor, 0, os.SEEK_END)
        _ = os.lseek(descriptor, max(0, end - _STARTUP_DIAGNOSTIC_MAX_BYTES), os.SEEK_SET)
        payload = os.read(descriptor, _STARTUP_DIAGNOSTIC_MAX_BYTES)
    except OSError:
        return "unavailable"
    finally:
        os.close(descriptor)
    normalized = " ".join(redact_secrets(payload.decode("utf-8", errors="replace")).split())
    if len(normalized) > _STARTUP_DIAGNOSTIC_MAX_CHARS:
        normalized = "…" + normalized[-(_STARTUP_DIAGNOSTIC_MAX_CHARS - 1) :]
    return normalized or "no output"


def wait_until_reachable(
    endpoint: str,
    process: Process,
    *,
    expected_identity: str,
    log_path: Path,
) -> None:
    deadline = time.monotonic() + _STARTUP_TIMEOUT_SECONDS
    while time.monotonic() < deadline:
        returncode = process.poll()
        if returncode is not None:
            detail = _startup_diagnostic(log_path)
            raise RuntimeError(f"Local Brain exited during startup with code {returncode}; diagnostic: {detail}")
        reachable, _detail = check_endpoint_reachable(endpoint)
        if reachable:
            return
        time.sleep(0.1)
    raise RuntimeError(f"Local Brain did not become reachable at {endpoint}")


def _signal_process_group(process_group: int, signum: signal.Signals | int) -> bool:
    """Signal the retained group without depending on its session leader."""
    try:
        os.killpg(process_group, signum)
    except ProcessLookupError:
        return False
    return True


def _signal_owned_process_group(
    process_group: int,
    signum: signal.Signals,
    *,
    expected_identity: str,
) -> bool:
    """Signal a group only while its leader PID is provably the captured process."""
    observed_identity = process_identity(process_group)
    if observed_identity is None:
        return False
    if observed_identity != expected_identity:
        raise RuntimeError("Local MCP Brain PID identity changed before process-group termination")
    return _signal_process_group(process_group, signum)


def _signal_owned_leader(
    leader: Process,
    signum: signal.Signals,
    *,
    expected_identity: str,
) -> None:
    """Signal only a live directly owned child or an identity-fenced leader."""
    if isinstance(leader, subprocess.Popen):
        if leader.poll() is None:
            if signum == signal.SIGTERM:
                leader.terminate()
            else:
                leader.kill()
        return
    observed_identity = process_identity(leader.pid)
    if observed_identity is None:
        return
    if observed_identity != expected_identity:
        raise RuntimeError("Local MCP Brain PID identity changed before process-group termination")
    if signum == signal.SIGTERM:
        leader.terminate()
    else:
        leader.kill()


def _wait_for_process_group_exit(
    process_group: int,
    *,
    timeout: float,
    leader: Process | None = None,
) -> bool:
    """Probe descendants in one retained group until its bounded deadline."""
    deadline = time.monotonic() + timeout
    while True:
        if leader is not None:
            _ = leader.poll()
        if not _signal_process_group(process_group, 0):
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(_PROCESS_GROUP_PROBE_INTERVAL_SECONDS, remaining))


def _terminate_managed_process_group(
    process_group: int,
    *,
    expected_identity: str,
    leader: Process | None = None,
) -> None:
    """Terminate a retained group, fencing each nonzero signal against PID reuse."""
    group_signalled = _signal_owned_process_group(
        process_group,
        signal.SIGTERM,
        expected_identity=expected_identity,
    )
    if not group_signalled and leader is not None:
        _signal_owned_leader(leader, signal.SIGTERM, expected_identity=expected_identity)
    if _wait_for_process_group_exit(
        process_group,
        timeout=_PROCESS_GROUP_TERMINATE_GRACE_SECONDS,
        leader=leader,
    ):
        return
    group_signalled = _signal_owned_process_group(
        process_group,
        signal.SIGKILL,
        expected_identity=expected_identity,
    )
    if not group_signalled and leader is not None:
        _signal_owned_leader(leader, signal.SIGKILL, expected_identity=expected_identity)
    if _wait_for_process_group_exit(
        process_group,
        timeout=_PROCESS_GROUP_KILL_GRACE_SECONDS,
        leader=leader,
    ):
        return
    raise RuntimeError(f"Local MCP Brain process group {process_group} is still running")


def stop_managed_process(pid: int, expected_identity: str) -> None:
    """Stop a persisted managed Brain only after its identity fence holds."""
    _terminate_managed_process_group(pid, expected_identity=expected_identity)


def stop_just_started_process(process: Process, *, expected_identity: str) -> None:
    """Stop and reap an owned Brain group even after its leader exits."""
    process_group = process.pid
    leader_running = process.poll() is None
    _terminate_managed_process_group(
        process_group,
        expected_identity=expected_identity,
        leader=process if leader_running else None,
    )
    try:
        _ = process.wait(timeout=_PROCESS_GROUP_TERMINATE_GRACE_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"Local MCP Brain leader {process_group} is still running") from error
