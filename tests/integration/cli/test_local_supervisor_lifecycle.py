"""Real subprocess lifecycle ownership for the local MCP supervisor."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import pytest
from contextunity.cli.local import mcp_supervisor
from contextunity.cli.local import supervisor as supervisor_module
from contextunity.cli.local.mcp_brain_runtime import BrainLease
from contextunity.cli.local.supervisor import LocalSupervisor
from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

_RUNTIME_DIR = Path("/runtime/contextunity-supervisor-test")
_WORKSPACE_ROOT = Path("/validated/contextunity")
_DEADLINE_SECONDS = 0.2
pytestmark = pytest.mark.forge_mcp


@dataclass(slots=True)
class _ForgeConfig:
    code_map_cache_reuse_enabled: bool = False
    code_map_refresh_max_delay_ms: int = 0
    code_map_refresh_quiet_delay_ms: int = 0
    jobs_idle_poll_ms: int = 0
    mcp_brain_port: int = 50_151
    mcp_brain_runtime_dir: Path = _RUNTIME_DIR
    mcp_brain_read_deadline_ms: int = 30_000
    mcp_capacity_global: int = 1
    mcp_capacity_heavy: int = 1
    mcp_capacity_long_poll: int = 1


@dataclass(slots=True)
class _ServiceConfig:
    enabled: bool = False
    url: str = ""


@dataclass(slots=True)
class _SecurityConfig:
    platform_secret: str = ""
    project_secret: str = ""


@dataclass(slots=True)
class _CliConfig:
    dev_mode: bool = False
    forge: _ForgeConfig = field(default_factory=_ForgeConfig)
    redis: _ServiceConfig = field(default_factory=_ServiceConfig)
    security: _SecurityConfig = field(default_factory=_SecurityConfig)
    shield: _ServiceConfig = field(default_factory=_ServiceConfig)


@dataclass(slots=True)
class _RecordedLease(BrainLease):
    events: list[str] = field(default_factory=list)
    alive: bool = True

    def release(self) -> None:
        self.events.append("release")

    def runtime_alive(self) -> bool:
        return self.alive


def _lease(*, events: list[str], alive: bool = True, write_enabled: bool = True) -> _RecordedLease:
    return _RecordedLease(
        endpoint="127.0.0.1:50151",
        lease_id="lease-1",
        runtime_dir=_RUNTIME_DIR,
        started=False,
        write_enabled=write_enabled,
        events=events,
        alive=alive,
    )


def _configure_lifecycle(monkeypatch: pytest.MonkeyPatch, *, credential_delay: float) -> None:
    def restart_delay(_bearer: str) -> float:
        return credential_delay

    def state_path(_endpoint: str, *, runtime_dir: Path) -> Path:
        return runtime_dir / "mcp-runtime.json"

    def platform_secret(_endpoint: str, *, runtime_dir: Path) -> str:
        _ = runtime_dir
        return "s" * 64

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _CliConfig)
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_supervisor, "credential_restart_delay", restart_delay)
    monkeypatch.setattr(mcp_supervisor, "runtime_state_path", state_path)
    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", platform_secret)


def _supervisor(monkeypatch: pytest.MonkeyPatch, lease: BrainLease) -> LocalSupervisor:
    def acquire(
        _endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> BrainLease:
        _ = (runtime_dir, workspace_root, brain_env_overrides)
        return lease

    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)
    return LocalSupervisor(mcp_mode=True, workspace_root=_WORKSPACE_ROOT)


async def _wait_for_exit(process: subprocess.Popen[bytes]) -> None:
    await asyncio.wait_for(asyncio.to_thread(process.wait), timeout=_DEADLINE_SECONDS)


def _start_without_processes(
    owner: LocalSupervisor, mode: str, *, write_contract_context: LocalMcpWriteContractContext, write_enabled: bool
) -> str:
    _ = (owner, mode, write_contract_context, write_enabled)
    return "reader-bearer"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_lifecycle_cancellation_terminates_owned_processes_and_releases_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    processes: list[subprocess.Popen[bytes]] = []
    started = asyncio.Event()
    _configure_lifecycle(monkeypatch, credential_delay=86_100.0)
    owner = _supervisor(monkeypatch, _lease(events=events))

    def start_paused(
        lifecycle_owner: LocalSupervisor,
        mode: str,
        *,
        write_contract_context: LocalMcpWriteContractContext,
        write_enabled: bool,
    ) -> str:
        _ = (mode, write_contract_context, write_enabled)
        for name in ("forge-mcp", "forge-jobs-worker"):
            process = subprocess.Popen([sys.executable, "-c", "import signal; signal.pause()"], start_new_session=True)
            lifecycle_owner.subprocesses[name] = process
            processes.append(process)
        started.set()
        return "reader-bearer"

    monkeypatch.setattr(LocalSupervisor, "start_forge_mcp", start_paused)
    task = asyncio.create_task(owner.run_mcp_forever())
    await asyncio.wait_for(started.wait(), timeout=_DEADLINE_SECONDS)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    await asyncio.gather(*(_wait_for_exit(process) for process in processes))
    assert events == ["release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.integration
@pytest.mark.parametrize(
    ("process_name", "message"), (("forge-mcp", "forge-mcp"), ("forge-jobs-worker", "forge-jobs-worker"))
)
@pytest.mark.asyncio
async def test_mcp_lifecycle_owned_process_death_releases_lease(
    monkeypatch: pytest.MonkeyPatch, process_name: Literal["forge-mcp", "forge-jobs-worker"], message: str
) -> None:
    events: list[str] = []
    processes: list[subprocess.Popen[bytes]] = []
    _configure_lifecycle(monkeypatch, credential_delay=86_100.0)
    owner = _supervisor(monkeypatch, _lease(events=events))

    def start_exiting(
        lifecycle_owner: LocalSupervisor,
        mode: str,
        *,
        write_contract_context: LocalMcpWriteContractContext,
        write_enabled: bool,
    ) -> str:
        _ = (mode, write_contract_context, write_enabled)
        process = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
        lifecycle_owner.subprocesses[process_name] = process
        processes.append(process)
        return "reader-bearer"

    monkeypatch.setattr(LocalSupervisor, "start_forge_mcp", start_exiting)
    with pytest.raises(RuntimeError, match=message):
        await asyncio.wait_for(owner.run_mcp_forever(), timeout=_DEADLINE_SECONDS)
    await asyncio.gather(*(_wait_for_exit(process) for process in processes))
    assert events == ["release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.integration
@pytest.mark.asyncio
async def test_mcp_lifecycle_retains_lease_while_writer_survives(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    _configure_lifecycle(monkeypatch, credential_delay=0.0)
    lease = _lease(events=events)
    owner = _supervisor(monkeypatch, lease)
    process = subprocess.Popen([sys.executable, "-c", "import signal; signal.pause()"], start_new_session=True)
    owner.subprocesses["forge-jobs-worker"] = process
    monkeypatch.setattr(LocalSupervisor, "start_forge_mcp", _start_without_processes)

    async def leave_processes_running(
        *, subprocesses: dict[str, subprocess.Popen[bytes]], reader_tasks: dict[str, asyncio.Task[None]]
    ) -> list[BaseException]:
        _ = (subprocesses, reader_tasks)
        return []

    monkeypatch.setattr(supervisor_module, "shutdown_processes", leave_processes_running)
    try:
        with pytest.raises(RuntimeError, match="lease retained while background writers remain active"):
            await owner.run_mcp_forever()
    finally:
        process.terminate()
        await _wait_for_exit(process)
    assert events == []
    assert owner.mcp_brain_lease is lease
