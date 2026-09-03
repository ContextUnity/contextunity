"""Cross-process local MCP Brain lifecycle contracts."""

from __future__ import annotations

import signal
import subprocess
import sys
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest


def test_startup_exit_reports_bounded_redacted_child_diagnostic(tmp_path: Path) -> None:
    """Startup failure names the child reason without exposing its inherited secret."""
    from contextunity.cli.local import mcp_brain_process

    class _ExitedProcess:
        pid = 7201
        returncode: int | None = 1

        def poll(self) -> int:
            return 1

        def terminate(self) -> None:
            return None

        def kill(self) -> None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            _ = timeout
            return 1

    log_path = tmp_path / "mcp-brain-0000000000000000.log"
    log_path.write_text("RuntimeError: address already in use\nCU_PLATFORM_SECRET=private-value\n", encoding="utf-8")

    with pytest.raises(RuntimeError, match="address already in use") as error:
        mcp_brain_process.wait_until_reachable(
            "127.0.0.1:50151",
            _ExitedProcess(),
            expected_identity="process-identity",
            log_path=log_path,
        )

    assert "private-value" not in str(error.value)
    assert "[REDACTED]" in str(error.value)


def test_forge_mcp_stderr_diagnostic_is_bounded_and_redacted(tmp_path: Path) -> None:
    """Forge child stderr is safe to surface when a pre-handshake exit occurs."""
    from contextunity.cli.local.mcp_process_diagnostics import child_startup_diagnostic

    log_path = tmp_path / "forge-mcp-0000000000000001.stderr.log"
    log_path.write_text("RuntimeError: startup failed\nCU_TOKEN=private-value", encoding="utf-8")

    diagnostic = child_startup_diagnostic(log_path)

    assert "startup failed" in diagnostic
    assert "private-value" not in diagnostic
    assert "[REDACTED]" in diagnostic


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

    def runtime_operational_env(_endpoint: str, *, runtime_dir: Path) -> dict[str, str]:
        _ = runtime_dir
        return {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        }

    def acquire_brain_lease(
        _endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> _Lease:
        _ = (runtime_dir, workspace_root, brain_env_overrides)
        return _Lease()

    def build_forge_subprocess_env(
        *,
        mode: str = "subprocess",
        env_overrides: dict[str, str] | None = None,
        include_operator_credentials: bool = True,
        workspace_root: Path | None = None,
    ) -> dict[str, str]:
        _ = (mode, env_overrides, include_operator_credentials, workspace_root)
        return {
            "CU_FORGE_BOOTSTRAP_BEARER": "operator-token",
            "FORGE_DOCS_SERVICE_BEARER": "service-token",
        }

    @contextmanager
    def mcp_runtime_environment() -> Generator[Path, None, None]:
        yield tmp_path

    monkeypatch.setattr(mcp_brain_runtime, "runtime_operational_env", runtime_operational_env)
    monkeypatch.setattr(mcp_brain_runtime, "acquire_brain_lease", acquire_brain_lease)
    monkeypatch.setattr(mcp, "build_forge_subprocess_env", build_forge_subprocess_env)
    monkeypatch.setattr(runtime_env, "mcp_runtime_environment", mcp_runtime_environment)
    docs_worker = SimpleNamespace(poll=lambda: None)

    def start_docs_worker(env: dict[str, str], **_kwargs: object) -> tuple[SimpleNamespace, str]:
        assert env["CU_FORGE_LOCAL_MCP_WORKER_CONTRACT"] == _Lease.worker_contract
        return docs_worker, "active"

    monkeypatch.setattr(mcp, "_start_docs_worker", start_docs_worker)

    def terminate_docs_worker(worker: SimpleNamespace) -> None:
        if worker is docs_worker:
            worker_stopped.write_text("stopped\n")

    monkeypatch.setattr(mcp, "_terminate_docs_worker", terminate_docs_worker)
    monkeypatch.setattr(mcp, "_run_forge_with_supervision", terminate_during_forge_run)

    assert mcp.run_local_mcp_stdio() == 128 + signal.SIGTERM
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

    def start(
        _log_path: Path, *, workspace_root: Path, env_overrides: dict[str, str] | None
    ) -> subprocess.Popen[bytes]:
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
