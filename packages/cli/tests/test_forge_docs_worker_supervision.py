"""CLI ownership contracts for the separate Forge documentation worker."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from collections.abc import Awaitable, Callable
from types import SimpleNamespace

import pytest


def test_supervisor_starts_docs_worker_with_safe_forge_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge

    subprocesses: dict[str, subprocess.Popen[bytes]] = {}
    reader_tasks: dict[str, asyncio.Task[None]] = {}
    process = SimpleNamespace()
    captured: dict[str, object] = {}

    async def stream_output(_name: str, _proc: subprocess.Popen[bytes]) -> None:
        return None

    def fake_spawn(
        *,
        name: str,
        cmd: list[str],
        cwd: str | None,
        env: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
    ) -> None:
        captured.update(name=name, cmd=cmd, cwd=cwd, env=env)
        _ = reader_tasks, stream_output_fn
        subprocesses[name] = process

    monkeypatch.setattr(
        forge,
        "_build_forge_env",
        lambda **_kwargs: {
            "CU_FORGE_MCP_BEARER": "operator-token",
            "CU_BRAIN_URL": "127.0.0.1:50151",
        },
    )
    monkeypatch.setattr(forge, "_spawn_forge_subprocess", fake_spawn)

    forge.start_forge_docs_worker_service(
        mode="subprocess",
        env_overrides={"CU_BRAIN_URL": "127.0.0.1:50151"},
        subprocesses=subprocesses,
        reader_tasks=reader_tasks,
        stream_output_fn=stream_output,
    )

    assert captured == {
        "name": "forge-jobs-worker",
        "cmd": [
            sys.executable,
            "-m",
            "contextunity.cli.local.forge_jobs_worker",
        ],
        "cwd": None,
        "env": {
            "CU_FORGE_MCP_BEARER": "operator-token",
            "CU_BRAIN_URL": "127.0.0.1:50151",
        },
    }


def test_local_jobs_worker_activates_forge_local_config(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    activated: list[str] = []
    expected_contract = f"sha256:{'a' * 64}"
    calls: list[tuple[bool, float, str]] = []

    def activate(service: str) -> None:
        activated.append(service)

    async def run_worker(
        *,
        once: bool,
        poll_seconds: float,
        active_guard: Callable[[], bool],
        worker_contract: str,
    ) -> None:
        assert active_guard()
        calls.append((once, poll_seconds, worker_contract))

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        activate,
    )
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)
    monkeypatch.setattr(
        forge_jobs_worker,
        "require_inherited_local_mcp_write_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "runtime_write_contract_fingerprint",
        lambda: expected_contract,
    )

    forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.5)

    assert activated == ["forge"]
    assert calls == [(True, 0.5, expected_contract)]


def test_local_jobs_worker_rejects_a_contractless_process_before_activation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
        McpWriteContractUnavailableError,
    )

    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        lambda _service: pytest.fail("activation must not run without a worker contract"),
    )

    with pytest.raises(McpWriteContractUnavailableError):
        forge_jobs_worker.run_local_forge_jobs_worker(once=True)


def test_local_jobs_worker_guard_detects_loaded_source_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge_jobs_worker

    expected_contract = f"sha256:{'a' * 64}"
    fingerprints = iter((expected_contract, f"sha256:{'b' * 64}"))
    monkeypatch.setattr(
        forge_jobs_worker,
        "require_inherited_local_mcp_write_contract",
        lambda: expected_contract,
    )
    monkeypatch.setattr(
        forge_jobs_worker,
        "runtime_write_contract_fingerprint",
        lambda: next(fingerprints),
    )
    guard = forge_jobs_worker.LocalForgeJobsWorkerGuard(
        expected_contract,
        check_interval_seconds=0,
    )

    assert guard() is True
    assert guard() is False


def test_local_jobs_worker_subprocess_fails_fast_without_inherited_contract() -> None:
    from contextunity.forge.mcp.write_contract import (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    )

    env = os.environ.copy()
    for name in (
        LOCAL_MCP_LEASE_ID_ENV,
        LOCAL_MCP_RUNTIME_STATE_ENV,
        LOCAL_MCP_WRITE_ENABLED_ENV,
    ):
        env.pop(name, None)

    completed = subprocess.run(
        [sys.executable, "-m", "contextunity.cli.local.forge_jobs_worker"],
        env=env,
        capture_output=True,
        check=False,
        timeout=10,
    )

    assert completed.returncode != 0


def test_stdio_launcher_terminates_and_reaps_owned_docs_worker_group(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []
    monkeypatch.setattr(
        mcp.os,
        "killpg",
        lambda pid, sig: events.append(f"killpg:{pid}:{sig.name}"),
    )

    class WorkerProcess:
        pid = 42

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            return 0

    mcp._terminate_docs_worker(WorkerProcess())

    assert events == ["killpg:42:SIGTERM", "wait:5"]


def test_stdio_launcher_escalates_worker_group_without_raising_from_cleanup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    events: list[str] = []
    monkeypatch.setattr(
        mcp.os,
        "killpg",
        lambda pid, sig: events.append(f"killpg:{pid}:{sig.name}"),
    )

    class StuckWorkerProcess:
        pid = 43

        def poll(self) -> int | None:
            return None

        def wait(self, timeout: float | None = None) -> int:
            events.append(f"wait:{timeout}")
            raise subprocess.TimeoutExpired("forge docs worker", timeout)

    mcp._terminate_docs_worker(StuckWorkerProcess())

    assert events == [
        "killpg:43:SIGTERM",
        "wait:5",
        "killpg:43:SIGKILL",
        "wait:2",
    ]
