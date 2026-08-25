"""Cross-process local MCP Brain lifecycle contracts."""

from __future__ import annotations

import multiprocessing
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Protocol
from unittest.mock import patch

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


def test_sigterm_releases_final_brain_lease(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SIGTERM must unwind the MCP launcher instead of orphaning its Brain."""
    from contextunity.cli import config as cli_config
    from contextunity.cli.local import mcp, mcp_brain_contract, mcp_brain_runtime, runtime_env
    from contextunity.worker import config as worker_config

    released = tmp_path / "released"
    worker_stopped = tmp_path / "worker-stopped"

    class _Lease:
        lease_id = "test-write-lease"
        write_enabled = True
        worker_contract = mcp_brain_contract.local_mcp_forge_worker_fingerprint()

        @staticmethod
        def runtime_alive() -> bool:
            return True

        def release(self) -> None:
            released.write_text("released\n")

    def terminate_during_forge_run(*_args: object, **_kwargs: object) -> None:
        signal.raise_signal(signal.SIGTERM)
        raise AssertionError("SIGTERM handler returned")

    monkeypatch.setattr(
        cli_config,
        "get_cli_config",
        lambda: SimpleNamespace(
            forge=SimpleNamespace(
                mcp_brain_runtime_dir=tmp_path,
                mcp_brain_read_deadline_ms=30_000,
            )
        ),
    )
    monkeypatch.setattr(runtime_env, "local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(worker_config, "reset_config", lambda: None)
    monkeypatch.setattr(
        mcp_brain_runtime,
        "runtime_operational_env",
        lambda *_args, **_kwargs: {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        },
    )
    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", lambda *_args, **_kwargs: _Lease())
    monkeypatch.setattr(
        mcp,
        "build_forge_subprocess_env",
        lambda **_kwargs: {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        },
    )
    docs_worker = SimpleNamespace(poll=lambda: None)
    def start_docs_worker(env: dict[str, str], **_kwargs: object) -> tuple[SimpleNamespace, str]:
        assert env["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == _Lease.worker_contract
        return docs_worker, "active"

    monkeypatch.setattr(mcp, "_start_docs_worker", start_docs_worker)
    monkeypatch.setattr(
        mcp,
        "_terminate_docs_worker",
        lambda worker: worker_stopped.write_text("stopped\n") if worker is docs_worker else None,
    )
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", terminate_during_forge_run)

    assert mcp._run_local_mcp_stdio(workspace_root=tmp_path) == 128 + signal.SIGTERM
    assert released.read_text() == "released\n"
    assert worker_stopped.read_text() == "stopped\n"


def test_reachability_timeout_terminates_and_reaps_only_started_process_group(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The lease owner cleans up once without signalling a foreign group."""
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    owned = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    foreign = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        start_new_session=True,
    )
    signals: list[tuple[int, signal.Signals | int]] = []
    waits: list[float | None] = []
    original_killpg = mcp_brain_process.os.killpg
    original_wait = owned.wait

    def killpg(process_group: int, signum: signal.Signals | int) -> None:
        if signum != 0:
            signals.append((process_group, signum))
        original_killpg(process_group, signum)

    def wait(timeout: float | None = None) -> int:
        waits.append(timeout)
        return original_wait(timeout=timeout)

    def unreachable(_endpoint: str) -> tuple[bool, str]:
        return False, "down"

    def start(_log_path: Path, *, workspace_root: Path, env_overrides: dict[str, str] | None) -> subprocess.Popen[bytes]:
        _ = (workspace_root, env_overrides)
        return owned

    original_monotonic = time.monotonic
    monotonic_values = iter((0.0, 21.0))

    def monotonic() -> float:
        return next(monotonic_values, original_monotonic())

    monkeypatch.setattr(mcp_brain_contract, "runtime_fingerprint", lambda: "current")
    monkeypatch.setattr(mcp_brain_contract, "local_mcp_forge_worker_fingerprint", lambda: "worker-current")
    monkeypatch.setattr(runtime, "check_endpoint_reachable", unreachable)
    monkeypatch.setattr(mcp_brain_process, "check_endpoint_reachable", unreachable)
    monkeypatch.setattr(mcp_brain_process, "start_brain", start)
    monkeypatch.setattr(mcp_brain_process.time, "monotonic", monotonic)
    monkeypatch.setattr(mcp_brain_process.os, "killpg", killpg)
    monkeypatch.setattr(owned, "wait", wait)

    try:
        with pytest.raises(RuntimeError, match="did not become reachable"):
            runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)

        assert signals == [(owned.pid, signal.SIGTERM)]
        assert waits == [5.0]
        assert foreign.poll() is None
    finally:
        for process in (owned, foreign):
            if process.poll() is None:
                process.kill()
            process.wait(timeout=5)


if __name__ == "__main__":
    _run_forked_borrowers_scenario(Path(sys.argv[1]))
