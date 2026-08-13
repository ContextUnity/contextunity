"""Subprocess lifecycle primitives for the local supervisor."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import time
from collections.abc import Awaitable, Callable

from contextunity.cli.io_stdio import read_binary_line
from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_NAME,
    SERVICE_COLORS,
    SUPPRESSED_PATTERNS,
    build_service_command,
    build_service_env,
)
from contextunity.cli.local.forge_credentials import build_forge_subprocess_env
from rich.console import Console

console = Console()

_PROCESS_GROUP_TERMINATE_GRACE_SECONDS = 5.0
_PROCESS_GROUP_KILL_GRACE_SECONDS = 2.0
_PROCESS_GROUP_PROBE_INTERVAL_SECONDS = 0.05


async def stream_output(name: str, proc: subprocess.Popen[bytes]) -> None:
    """Read subprocess stdout line-by-line and print with colored prefix."""
    stdout = proc.stdout
    if stdout is None:
        return
    color = SERVICE_COLORS.get(name, "white")
    prefix = f"[{color}]\\[{name}][/{color}]"
    loop = asyncio.get_running_loop()

    def _read_stdout_line() -> bytes:
        return read_binary_line(stdout)

    try:
        while proc.poll() is None:
            line_obj = await loop.run_in_executor(None, _read_stdout_line)
            if not line_obj:
                break
            text = line_obj.decode("utf-8", errors="replace").rstrip()
            if not text or any(pattern in text for pattern in SUPPRESSED_PATTERNS):
                continue
            console.print(f"{prefix} {text}")
    except (ValueError, OSError):
        pass


def start_service_subprocess(
    *,
    name: str,
    cmd: list[str],
    cwd: str | None,
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> tuple[subprocess.Popen[bytes], asyncio.Task[None]]:
    """Start one service with colored output streaming."""
    console.print(f"[cyan]Starting {name} subprocess...[/cyan]")
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=build_service_env(),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    return proc, asyncio.ensure_future(stream_output_fn(name, proc))


def restart_service(
    *,
    name: str,
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
) -> None:
    """Restart one managed service with its canonical process environment."""
    if name not in subprocesses:
        return
    old_reader = reader_tasks.pop(name, None)
    if old_reader and not old_reader.done():
        _ = old_reader.cancel()
    proc = subprocesses[name]
    terminate_process(name, proc)
    time.sleep(0.5)

    cmd, cwd = build_service_command(name)
    if name in {"forge", "forge-mcp", FORGE_JOBS_WORKER_NAME}:
        env = build_forge_subprocess_env()
    else:
        env = build_service_env()
    new_proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    subprocesses[name] = new_proc
    reader_tasks[name] = asyncio.ensure_future(stream_output_fn(name, new_proc))
    console.print(f"[green]✓ {name} restarted[/green]")


def _known_process_group(proc: subprocess.Popen[bytes]) -> int | None:
    """Return the group ID assigned when the managed session was created."""
    pid = getattr(proc, "pid", None)
    if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0:
        return pid
    return None


def _signal_process_group(process_group: int, signum: signal.Signals | int) -> bool:
    """Signal a retained process group without depending on its leader."""
    try:
        os.killpg(process_group, signum)
    except (ProcessLookupError, OSError):
        return False
    return True


def _process_group_is_alive(process_group: int) -> bool:
    """Probe whether any descendant remains in the retained group."""
    return _signal_process_group(process_group, 0)


def _wait_for_process_group_exit(process_group: int, *, timeout: float) -> bool:
    """Wait only for descendants in one known process group to exit."""
    deadline = time.monotonic() + timeout
    while _process_group_is_alive(process_group):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        time.sleep(min(_PROCESS_GROUP_PROBE_INTERVAL_SECONDS, remaining))
    return True


def _signal_process_leader(proc: subprocess.Popen[bytes], signum: signal.Signals) -> None:
    """Fall back to the leader only when no managed group can be signalled."""
    send_signal = getattr(proc, "send_signal", None)
    if callable(send_signal):
        try:
            send_signal(signum)
        except (ProcessLookupError, OSError):
            pass
        return
    fallback = getattr(proc, "kill" if signum is signal.SIGKILL else "terminate", None)
    if callable(fallback):
        try:
            fallback()
        except (ProcessLookupError, OSError):
            pass
    return


def terminate_process(name: str, proc: subprocess.Popen[bytes]) -> None:
    """Terminate a managed group, then reap its leader independently."""
    console.print(f"[cyan]Stopping {name}...[/cyan]")
    process_group = _known_process_group(proc)
    leader_running = proc.poll() is None
    graceful_started_at = time.monotonic()
    group_signalled = process_group is not None and _signal_process_group(process_group, signal.SIGTERM)
    if not group_signalled and leader_running:
        _signal_process_leader(proc, signal.SIGTERM)
    leader_reaped = False
    try:
        _ = proc.wait(timeout=_PROCESS_GROUP_TERMINATE_GRACE_SECONDS)
        leader_reaped = True
    except subprocess.TimeoutExpired:
        pass

    graceful_remaining = max(
        0.0,
        _PROCESS_GROUP_TERMINATE_GRACE_SECONDS - (time.monotonic() - graceful_started_at),
    )
    group_stopped = process_group is None or _wait_for_process_group_exit(process_group, timeout=graceful_remaining)
    if not group_stopped:
        group_signalled = process_group is not None and _signal_process_group(process_group, signal.SIGKILL)
        if not group_signalled and proc.poll() is None:
            _signal_process_leader(proc, signal.SIGKILL)
        group_stopped = process_group is None or _wait_for_process_group_exit(
            process_group,
            timeout=_PROCESS_GROUP_KILL_GRACE_SECONDS,
        )
    if not leader_reaped:
        try:
            _ = proc.wait(timeout=_PROCESS_GROUP_KILL_GRACE_SECONDS)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Failed to stop {name}; pid {proc.pid} is still running") from error
    if not group_stopped:
        raise RuntimeError(f"Failed to stop {name}; process group {process_group} is still running")


async def shutdown_processes(
    *,
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
) -> list[BaseException]:
    """Stop managed subprocesses and collect every cleanup failure."""
    errors: list[BaseException] = []
    for name, proc in list(subprocesses.items()):
        try:
            terminate_process(name, proc)
        except BaseException as error:
            errors.append(error)
        try:
            stopped = proc.poll() is not None
        except BaseException as error:
            errors.append(error)
            stopped = False
        if stopped:
            subprocesses.pop(name, None)

    tasks = tuple(reader_tasks.values())
    for task in tasks:
        _ = task.cancel()
    if tasks:
        results = await asyncio.gather(*tasks, return_exceptions=True)
        errors.extend(
            result
            for result in results
            if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError)
        )
    reader_tasks.clear()
    return errors
