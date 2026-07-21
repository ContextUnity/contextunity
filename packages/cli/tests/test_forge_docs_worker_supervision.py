"""CLI ownership contracts for the separate Forge documentation worker."""

from __future__ import annotations

import asyncio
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
    calls: list[tuple[bool, float]] = []

    def activate(service: str) -> None:
        activated.append(service)

    async def run_worker(*, once: bool, poll_seconds: float) -> None:
        calls.append((once, poll_seconds))

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_local_service_config",
        activate,
    )
    monkeypatch.setattr("contextunity.forge.jobs.worker.run_worker", run_worker)

    forge_jobs_worker.run_local_forge_jobs_worker(once=True, poll_seconds=0.5)

    assert activated == ["forge"]
    assert calls == [(True, 0.5)]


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
