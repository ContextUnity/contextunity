"""Forked process lifecycle evidence for the local MCP Brain runtime."""

from __future__ import annotations

import multiprocessing
import subprocess
import sys
from pathlib import Path
from typing import Protocol
from unittest.mock import patch

import pytest

pytestmark = pytest.mark.forge_mcp


class _FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = 0

    def kill(self) -> None:
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        assert self.returncode is not None
        return self.returncode


class _Event(Protocol):
    def set(self) -> None: ...

    def wait(self, timeout: float | None = None) -> bool: ...


def _run_forked_borrowers_scenario(tmp_path: Path) -> None:
    """Exercise forked borrowers from a fresh, single-threaded interpreter."""
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_process, mcp_brain_state
    from contextunity.cli.local import mcp_brain_runtime as runtime

    context = multiprocessing.get_context("fork")
    endpoint_marker = tmp_path / "reachable"
    starts = tmp_path / "starts"
    stops = tmp_path / "stops"
    original_identity = mcp_brain_state.process_identity

    def process_identity(pid: int) -> str | None:
        return "proc-7101" if pid == 7101 else original_identity(pid)

    def probe(_endpoint: str) -> tuple[bool, str]:
        return endpoint_marker.exists(), "probe"

    def start(_log_path: Path, **_kwargs: object) -> _FakeProcess:
        starts.write_text("start\n")
        endpoint_marker.touch()
        return _FakeProcess(7101)

    def stop(_pid: int, _identity: str) -> None:
        stops.write_text("stop\n")
        endpoint_marker.unlink(missing_ok=True)

    with (
        patch.object(runtime, "check_endpoint_reachable", probe),
        patch.object(mcp_brain_process, "check_endpoint_reachable", probe),
        patch.object(mcp_brain_contract, "runtime_fingerprint", lambda: "current"),
        patch.object(mcp_brain_state, "process_identity", process_identity),
        patch.object(mcp_brain_process, "start_brain", start),
        patch.object(mcp_brain_process, "stop_managed_process", stop),
    ):
        first_ready, second_ready = context.Event(), context.Event()
        first_release, second_release = context.Event(), context.Event()

        def borrower(ready: _Event, release: _Event) -> None:
            lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)
            ready.set()
            if not release.wait(timeout=5):
                raise RuntimeError("test borrower release timed out")
            lease.release()

        first = context.Process(target=borrower, args=(first_ready, first_release))
        second = context.Process(target=borrower, args=(second_ready, second_release))
        first.start()
        assert first_ready.wait(timeout=5)
        second.start()
        assert second_ready.wait(timeout=5)
        assert starts.read_text().splitlines() == ["start"]

        first_release.set()
        first.join(timeout=5)
        assert first.exitcode == 0
        assert not stops.exists()
        assert second.is_alive()

        second_release.set()
        second.join(timeout=5)
        assert second.exitcode == 0
        assert stops.read_text().splitlines() == ["stop"]


@pytest.mark.integration
def test_forked_borrowers_coordinate_process_lifecycle(tmp_path: Path) -> None:
    """Forked borrowers run outside pytest's multi-threaded process."""
    result = subprocess.run(
        [sys.executable, __file__, str(tmp_path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stdout + result.stderr


if __name__ == "__main__":
    _run_forked_borrowers_scenario(Path(sys.argv[1]))
