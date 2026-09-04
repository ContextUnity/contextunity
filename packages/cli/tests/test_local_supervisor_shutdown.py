"""Composed local-MCP supervisor lifecycle contracts."""

from __future__ import annotations

import asyncio
import threading
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from contextunity.cli.local import mcp_supervisor
from contextunity.cli.local.mcp_brain_runtime import BrainLease
from contextunity.cli.local.supervisor import LocalSupervisor
from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext

_RUNTIME_DIR = Path("/runtime/contextunity-supervisor-test")
_WORKSPACE_ROOT = Path("/validated/contextunity")
_DEADLINE_SECONDS = 0.2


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


@pytest.fixture(autouse=True)
def disable_real_service_config_activation(monkeypatch: pytest.MonkeyPatch) -> None:
    def activate_configs() -> None:
        return None

    monkeypatch.setattr(
        "contextunity.cli.local.activation.activate_all_local_service_configs",
        activate_configs,
    )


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
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )
    monkeypatch.setattr(
        mcp_supervisor,
        "credential_restart_delay",
        restart_delay,
    )
    monkeypatch.setattr(
        mcp_supervisor,
        "runtime_state_path",
        state_path,
    )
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


def _start_without_processes(
    owner: LocalSupervisor,
    mode: str,
    *,
    write_contract_context: LocalMcpWriteContractContext,
    write_enabled: bool,
) -> str:
    _ = (owner, mode, write_contract_context, write_enabled)
    return "reader-bearer"


@pytest.mark.asyncio
async def test_mcp_lifecycle_rejects_incompatible_lease_before_start(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    _configure_lifecycle(monkeypatch, credential_delay=0.0)
    owner = _supervisor(monkeypatch, _lease(events=events, write_enabled=False))

    with pytest.raises(RuntimeError, match="write contract is incompatible"):
        await owner.run_mcp_forever()

    assert events == ["release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_lifecycle_confines_runtime_secret_to_brain_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    captured: dict[str, object] = {}

    def acquire(
        endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> BrainLease:
        captured.update(
            endpoint=endpoint,
            runtime_dir=runtime_dir,
            workspace_root=workspace_root,
            brain_env_overrides=brain_env_overrides,
        )
        return lease

    lease = _lease(events=events)

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _CliConfig)
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )

    def platform_secret(_endpoint: str, *, runtime_dir: Path) -> str:
        _ = runtime_dir
        return "s" * 64

    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", platform_secret)
    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)

    owner = LocalSupervisor(mcp_mode=True, workspace_root=_WORKSPACE_ROOT)
    assert await owner.ensure_mcp_brain() is False
    assert captured == {
        "endpoint": "127.0.0.1:50151",
        "runtime_dir": _RUNTIME_DIR,
        "workspace_root": _WORKSPACE_ROOT,
        "brain_env_overrides": {
            "CU_PLATFORM_SECRET": "s" * 64,
            "CU_BRAIN_READ_BULKHEAD_DEADLINE_MS": "30000",
        },
    }


@pytest.mark.asyncio
async def test_mcp_lifecycle_expires_credential_then_releases_lease(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []
    _configure_lifecycle(monkeypatch, credential_delay=0.0)
    owner = _supervisor(monkeypatch, _lease(events=events))
    monkeypatch.setattr(LocalSupervisor, "start_forge_mcp", _start_without_processes)

    await owner.run_mcp_forever()

    assert events == ["release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_lifecycle_brain_death_releases_lease(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []
    _configure_lifecycle(monkeypatch, credential_delay=86_100.0)
    owner = _supervisor(monkeypatch, _lease(events=events, alive=False))
    monkeypatch.setattr(LocalSupervisor, "start_forge_mcp", _start_without_processes)

    with pytest.raises(RuntimeError, match="managed runtime exited or its source contract changed"):
        await asyncio.wait_for(owner.run_mcp_forever(), timeout=_DEADLINE_SECONDS)

    assert events == ["release"]
    assert owner.mcp_brain_lease is None


@pytest.mark.asyncio
async def test_mcp_brain_acquisition_cancellation_releases_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = threading.Event()
    complete = threading.Event()
    events: list[str] = []
    lease = _lease(events=events, alive=False)

    def acquire(
        endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path | None = None,
        brain_env_overrides: dict[str, str] | None = None,
    ) -> BrainLease:
        _ = (endpoint, runtime_dir, workspace_root, brain_env_overrides)
        started.set()
        if not complete.wait(_DEADLINE_SECONDS):
            raise TimeoutError("test acquisition did not receive cancellation completion")
        return lease

    monkeypatch.setattr("contextunity.cli.config.get_cli_config", _CliConfig)
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.local_mcp_brain_url",
        lambda: "127.0.0.1:50151",
    )

    def platform_secret(_endpoint: str, *, runtime_dir: Path) -> str:
        _ = runtime_dir
        return "s" * 64

    monkeypatch.setattr(mcp_supervisor, "local_mcp_platform_secret", platform_secret)
    monkeypatch.setattr(mcp_supervisor, "acquire_brain_lease", acquire)
    owner = LocalSupervisor(mcp_mode=True, workspace_root=_WORKSPACE_ROOT)

    task = asyncio.create_task(mcp_supervisor.ensure_mcp_brain(owner))
    assert await asyncio.to_thread(started.wait, _DEADLINE_SECONDS)
    task.cancel()
    complete.set()

    with pytest.raises(asyncio.CancelledError):
        await task

    assert events == ["release"]
    assert owner.mcp_brain_lease is None
