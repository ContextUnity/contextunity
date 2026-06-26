"""TUI subprocess lifecycle — start, stop, restart managed services."""

from __future__ import annotations

import atexit
import os
import signal
import subprocess
from collections.abc import Callable

from contextunity.cli.local import build_service_command, build_service_env


class ServiceProcessManager:
    """Owns subprocess lifecycle for TUI-managed services.

    Decoupled from Textual — communicates via ``on_log`` / ``on_service_output``
    callbacks so the App can route messages to the correct RichLog widget.
    """

    def __init__(
        self,
        *,
        on_log: Callable[[str], None],
    ) -> None:
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._killed_pids: set[int] = set()
        self._on_log: Callable[[str], None] = on_log
        _ = atexit.register(self._atexit_cleanup)

    # ── Single-service operations ─────────────────────────────

    def start_one(self, name: str) -> subprocess.Popen[bytes]:
        """Start a single service and return the Popen handle."""
        cmd, cwd = build_service_command(name)
        if name in {"forge", "forge-mcp"}:
            from contextunity.cli.local.forge import build_forge_subprocess_env

            env = build_forge_subprocess_env()
        else:
            env = build_service_env()
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self._procs[name] = proc
        self._on_log(f"[cyan]Started {name} (pid={proc.pid})[/cyan]")
        return proc

    def stop_one(self, name: str) -> None:
        """Stop a single service subprocess."""
        proc = self._procs.pop(name, None)
        if not proc:
            return
        self._terminate_and_reap(proc)

    def restart_one(self, name: str) -> subprocess.Popen[bytes]:
        """Stop then start a single service.  Returns the new Popen."""
        self.stop_one(name)
        return self.start_one(name)

    # ── Bulk operations ───────────────────────────────────────

    def start_all(self, services: tuple[str, ...]) -> dict[str, subprocess.Popen[bytes]]:
        """Start every service.  Returns {name: proc} map for reader setup."""
        return {name: self.start_one(name) for name in services}

    def stop_all(self) -> None:
        """Two-phase bulk shutdown: SIGTERM all, then wait with SIGKILL fallback."""
        procs = list(self._procs.values())
        for proc in procs:
            if proc.poll() is None:
                self._killed_pids.add(proc.pid)
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except (ProcessLookupError, OSError):
                    try:
                        proc.terminate()
                    except OSError:
                        pass
        for proc in procs:
            try:
                _ = proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    try:
                        proc.kill()
                    except OSError:
                        pass
                try:
                    _ = proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        self._procs.clear()

    # ── Fast shutdown (non-blocking) ─────────────────────────

    def close_pipes(self) -> None:
        """Close stdout pipes to unblock any threads blocked on readline().

        Must be called BEFORE stop_all() during shutdown so that reader
        threads exit immediately instead of deadlocking on call_from_thread.
        """
        for proc in self._procs.values():
            if proc.stdout:
                try:
                    proc.stdout.close()
                except OSError:
                    pass

    def kill_all(self) -> None:
        """Send SIGTERM to all process groups without blocking waits.

        Designed only as a last-resort non-blocking path. Process handles stay
        tracked so the atexit handler can SIGKILL any survivors.
        """
        for proc in self._procs.values():
            if proc.poll() is not None:
                continue
            self._killed_pids.add(proc.pid)
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (ProcessLookupError, OSError):
                try:
                    proc.terminate()
                except OSError:
                    pass

    # ── Queries ───────────────────────────────────────────────

    def is_intentionally_killed(self, pid: int) -> bool:
        """Check if a PID was killed by us (suppress crash log)."""
        return pid in self._killed_pids

    def clear_killed(self) -> None:
        self._killed_pids.clear()

    # ── Safety net ────────────────────────────────────────────

    def _atexit_cleanup(self) -> None:
        """Last-resort cleanup when the interpreter exits.

        Sends SIGKILL to every managed process group that is still alive.
        This handles the case where on_unmount was never called or
        kill_all left survivors that didn't respond to SIGTERM.
        """
        for proc in self._procs.values():
            if proc.poll() is not None:
                continue
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, OSError):
                try:
                    proc.kill()
                except OSError:
                    pass

    def _terminate_and_reap(self, proc: subprocess.Popen[bytes]) -> None:
        """Terminate one process group and wait until its port can be released."""
        if proc.poll() is not None:
            return
        self._killed_pids.add(proc.pid)
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, OSError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            _ = proc.wait(timeout=3)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, OSError):
            try:
                proc.kill()
            except OSError:
                return
        try:
            _ = proc.wait(timeout=1)
        except subprocess.TimeoutExpired:
            pass
