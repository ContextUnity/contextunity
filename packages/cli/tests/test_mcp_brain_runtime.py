"""Shared local MCP Brain lifecycle contracts."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest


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


def test_runtime_state_rejects_malformed_field_types(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = tmp_path / "runtime.json"
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "pid": "not-an-integer",
                "process_identity": "proc-7001",
                "leases": {},
            }
        )
    )

    assert runtime._read_state(state_path) is None


def test_two_leases_share_one_brain_and_last_release_stops_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    process = _FakeProcess(7101)
    starts: list[int] = []
    stops: list[int] = []
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        starts.append(process.pid)
        reachable = True
        return process

    def stop(pid: int, _identity: str) -> None:
        nonlocal reachable
        stops.append(pid)
        reachable = False

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)

    first = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    second = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert starts == [7101]
    first.release()
    assert stops == []
    second.release()
    assert stops == [7101]


def test_final_owner_reaps_started_brain_through_process_handle(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7102)
    reachable = False

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def start(_log_path: Path) -> _StartedProcess:
        nonlocal reachable
        reachable = True
        return process

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("final owner must reap through its process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_start_brain", start)
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)
    lease.release()

    assert process.terminated
    assert process.waited
    assert not runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path).exists()


def test_final_owner_reaps_real_subprocess_within_client_grace(tmp_path: Path) -> None:
    """Final release must finish before the MCP client's two-second kill fallback."""
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        process_identity = runtime._process_identity(process.pid)
        borrower_identity = runtime._process_identity(os.getpid())
        assert process_identity is not None
        assert borrower_identity is not None
        state_path.write_text(
            json.dumps(
                {
                    "schema": 1,
                    "endpoint": endpoint,
                    "fingerprint": "current",
                    "pid": process.pid,
                    "process_identity": process_identity,
                    "leases": {
                        "owner": {
                            "pid": os.getpid(),
                            "process_identity": borrower_identity,
                        }
                    },
                }
            )
        )
        lease = runtime.BrainLease(
            endpoint=endpoint,
            lease_id="owner",
            runtime_dir=tmp_path,
            started=True,
            _owned_process=process,
        )

        started_at = time.monotonic()
        lease.release()

        assert time.monotonic() - started_at < 2.0
        assert process.returncode is not None
        assert not state_path.exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)


def test_stale_managed_runtime_is_restarted_before_leasing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "old",
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {},
            }
        )
    )
    reachable = True
    stopped: list[int] = []
    new_process = _FakeProcess(7002)

    def probe(_endpoint: str) -> tuple[bool, str]:
        return reachable, "ready" if reachable else "down"

    def stop(pid: int, _identity: str) -> None:
        nonlocal reachable
        stopped.append(pid)
        reachable = False

    def start(_log_path: Path) -> _FakeProcess:
        nonlocal reachable
        reachable = True
        return new_process

    monkeypatch.setattr(runtime, "check_endpoint_reachable", probe)
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", stop)
    monkeypatch.setattr(runtime, "_start_brain", start)

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert stopped == [7001]
    state = json.loads(state_path.read_text())
    assert state["fingerprint"] == "current"
    assert state["pid"] == 7002
    lease.release()


def test_started_brain_is_stopped_when_state_publication_is_interrupted(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    class _Interrupted(BaseException):
        pass

    class _StartedProcess(_FakeProcess):
        terminated = False
        waited = False

        def terminate(self) -> None:
            self.terminated = True

        def kill(self) -> None:
            raise AssertionError("graceful termination should be sufficient")

        def wait(self, timeout: float | None = None) -> int:
            assert timeout == 5.0
            self.waited = True
            self.returncode = 0
            return 0

    process = _StartedProcess(7003)
    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)

    def interrupt_state_publication(*_args: object) -> None:
        raise _Interrupted

    def reject_pid_only_stop(*_args: object) -> None:
        raise AssertionError("owned child must use process handle")

    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(runtime, "_start_brain", lambda _log_path: process)
    monkeypatch.setattr(runtime, "_wait_until_reachable", lambda *_args: None)
    monkeypatch.setattr(runtime, "_process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "_stop_managed_process", reject_pid_only_stop)
    monkeypatch.setattr(runtime, "_write_state", interrupt_state_publication)

    with pytest.raises(_Interrupted):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    assert process.terminated
    assert process.waited
    assert not state_path.exists()


def test_reachable_unmanaged_endpoint_is_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(
        runtime,
        "check_endpoint_reachable",
        lambda _endpoint: (True, "ready"),
    )
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")

    with pytest.raises(RuntimeError, match="not managed by the local MCP runtime"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)


def test_dead_borrower_lease_is_pruned(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    state_path = runtime.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": "127.0.0.1:50151",
                "fingerprint": "current",
                "pid": 7001,
                "process_identity": "proc-7001",
                "leases": {"dead": {"pid": 9999, "process_identity": "gone"}},
            }
        )
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (True, "ready"))
    monkeypatch.setattr(runtime, "_runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(
        runtime,
        "_process_identity",
        lambda pid: None if pid == 9999 else f"proc-{pid}",
    )

    lease = runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path)

    state = json.loads(state_path.read_text())
    assert "dead" not in state["leases"]
    assert len(state["leases"]) == 1
    monkeypatch.setattr(runtime, "_stop_managed_process", lambda *_args: None)
    lease.release()
