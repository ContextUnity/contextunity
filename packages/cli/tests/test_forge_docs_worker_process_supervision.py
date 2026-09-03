"""CLI process-supervision contracts for the Forge documentation worker."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from collections.abc import Callable
from typing import Literal

import pytest


def test_embedding_worker_rejects_missing_bearer_without_runtime_warning(
    monkeypatch: pytest.MonkeyPatch,
    recwarn: pytest.WarningsRecorder,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.core.exceptions import ConfigurationError

    expected_contract = f"sha256:{'a' * 64}"
    worker_started = False

    async def run_worker(
        *,
        once: bool,
        poll_seconds: float,
        active_guard: Callable[[], bool] | None = None,
        worker_contract: str | None = None,
        readiness: Callable[[Literal["active", "standby"]], None] | None = None,
        on_active: Callable[[], None] | None = None,
    ) -> None:
        _ = once, poll_seconds, active_guard, worker_contract, readiness, on_active
        nonlocal worker_started
        worker_started = True

    def guard_factory(_contract: str) -> Callable[[], bool]:
        return lambda: True

    def activate(_service: str) -> None:
        return None

    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.delenv("FORGE_DOCS_SERVICE_BEARER", raising=False)
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", guard_factory)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", activate)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)

    with pytest.raises(ConfigurationError, match="bounded service configuration"):
        forge_jobs_worker.run_local_forge_jobs_worker()

    assert worker_started is False
    assert not [warning for warning in recwarn if issubclass(warning.category, RuntimeWarning)]


def test_local_jobs_worker_runs_embeddings_in_its_sanitized_child(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    calls: list[str] = []
    embedding_context_lease_id: str | None = None

    async def run_worker(
        *,
        once: bool,
        poll_seconds: float,
        active_guard: Callable[[], bool] | None = None,
        worker_contract: str | None = None,
        readiness: Callable[[Literal["active", "standby"]], None] | None = None,
        on_active: Callable[[], None] | None = None,
    ) -> None:
        _ = once, poll_seconds, active_guard
        assert worker_contract == expected_contract
        assert readiness is not None
        assert on_active is not None
        calls.append("jobs")
        readiness("active")
        on_active()

    async def run_embeddings(
        *,
        brain_url: str | None = None,
        stop_requested: Callable[[], bool] | None = None,
        on_ready: Callable[[], None] | None = None,
        service_bearer: str,
        write_contract_context: object | None = None,
    ) -> None:
        nonlocal embedding_context_lease_id
        _ = stop_requested, on_ready
        assert brain_url == "127.0.0.1:50151"
        assert service_bearer == "bounded-writer"
        assert write_contract_context is not None
        lease_id = getattr(write_contract_context, "lease_id", None)
        assert isinstance(lease_id, str)
        embedding_context_lease_id = lease_id
        calls.append("embeddings")

    def guard_factory(_contract: str) -> Callable[[], bool]:
        return lambda: True

    def activate(_service: str) -> None:
        return None

    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-writer")
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", "127.0.0.1:50151")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_RUNTIME_STATE", "/runtime/state.json")
    monkeypatch.setenv("CU_FORGE_LOCAL_MCP_LEASE_ID", "lease-1")
    monkeypatch.setattr(forge_jobs_worker, "require_inherited_local_mcp_write_contract", lambda: expected_contract)
    monkeypatch.setattr(forge_jobs_worker, "LocalForgeJobsWorkerGuard", guard_factory)
    monkeypatch.setattr("contextunity.cli.local.activation.activate_local_service_config", activate)
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr("contextunity.cli.local.doc_embeddings.run_doc_embedding_loop", run_embeddings)

    forge_jobs_worker.run_local_forge_jobs_worker()

    assert calls == ["jobs", "embeddings"]
    assert embedding_context_lease_id == "lease-1"


def test_public_termination_reports_worker_that_survives_escalation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The public process terminator reports a worker still alive after escalation."""
    from contextunity.cli.local import supervisor_process

    process = subprocess.Popen(
        [sys.executable, "-c", "import signal; signal.pause()"],
        start_new_session=True,
    )
    real_killpg = os.killpg
    real_wait = process.wait
    signals: list[signal.Signals | int] = []
    wait_timeouts: list[float] = []
    monotonic_values = iter((0.0, 5.0, 7.0, 7.0, 7.0, 9.0))

    def retain_process_group(_pid: int, sig: signal.Signals | int) -> None:
        signals.append(sig)

    def wait_without_reaping(timeout: float | None = None) -> int:
        assert timeout is not None
        wait_timeouts.append(timeout)
        raise subprocess.TimeoutExpired("docs worker", timeout or 0.0)

    monkeypatch.setattr(supervisor_process.os, "killpg", retain_process_group)
    monkeypatch.setattr(process, "wait", wait_without_reaping)
    monkeypatch.setattr(supervisor_process.time, "monotonic", lambda: next(monotonic_values))
    try:
        with pytest.raises(RuntimeError, match="still running"):
            supervisor_process.terminate_process("docs worker", process)
        assert signal.SIGTERM in signals
        assert signal.SIGKILL in signals
        assert wait_timeouts == [5.0, 2.0]
        assert process.poll() is None
    finally:
        if process.poll() is None:
            real_killpg(process.pid, signal.SIGKILL)
            real_wait(timeout=1)
