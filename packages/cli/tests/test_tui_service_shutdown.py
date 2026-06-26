"""TUI subprocess shutdown contracts."""

from __future__ import annotations

import signal
import subprocess
from io import BytesIO

from contextunity.cli.tui.services import ServiceProcessManager


class _FakeProc:
    def __init__(self, pid: int, *, timeout_once: bool = False) -> None:
        self.pid = pid
        self.stdout = BytesIO()
        self.wait_calls = 0
        self.killed = False
        self.terminated = False
        self._running = True
        self._timeout_once = timeout_once

    def poll(self) -> int | None:
        return None if self._running else 0

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        self.wait_calls += 1
        if self._timeout_once and self.wait_calls == 1:
            raise subprocess.TimeoutExpired(cmd="fake", timeout=timeout)
        self._running = False
        return 0

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        self.killed = True
        self._running = False


def test_stop_all_waits_and_sigkills_timeout(
    monkeypatch,
) -> None:
    sent: list[tuple[int, signal.Signals]] = []
    proc = _FakeProc(1234, timeout_once=True)
    manager = ServiceProcessManager(on_log=lambda _: None)
    manager._procs["forge"] = proc  # noqa: SLF001

    monkeypatch.setattr("os.getpgid", lambda pid: pid)
    monkeypatch.setattr("os.killpg", lambda pgid, sig: sent.append((pgid, sig)))

    manager.stop_all()

    assert sent == [(1234, signal.SIGTERM), (1234, signal.SIGKILL)]
    assert proc.wait_calls == 2
    assert manager._procs == {}  # noqa: SLF001


def test_kill_all_keeps_processes_for_atexit_fallback(monkeypatch) -> None:
    sent: list[tuple[int, signal.Signals]] = []
    proc = _FakeProc(5678)
    manager = ServiceProcessManager(on_log=lambda _: None)
    manager._procs["forge"] = proc  # noqa: SLF001

    monkeypatch.setattr("os.getpgid", lambda pid: pid)
    monkeypatch.setattr("os.killpg", lambda pgid, sig: sent.append((pgid, sig)))

    manager.kill_all()

    assert sent == [(5678, signal.SIGTERM)]
    assert manager._procs["forge"] is proc  # noqa: SLF001
    manager._procs.clear()  # noqa: SLF001
