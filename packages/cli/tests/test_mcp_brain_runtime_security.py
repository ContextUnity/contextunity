"""Filesystem and ownership regressions for the local MCP Brain runtime."""

from __future__ import annotations

import multiprocessing
import signal
import stat
import subprocess
import sys
from pathlib import Path

import pytest


class _OwnedProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None
        self.terminated = False
        self.waited = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True

    def kill(self) -> None:
        raise AssertionError("graceful termination should be sufficient")

    def wait(self, timeout: float | None = None) -> int:
        assert timeout == 5.0
        self.waited = True
        self.returncode = 0
        return 0


def test_local_mcp_platform_secret_is_stable_private_and_endpoint_scoped(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    first = runtime.local_mcp_platform_secret("127.0.0.1:50151", runtime_dir=tmp_path)
    repeated = runtime.local_mcp_platform_secret("127.0.0.1:50151", runtime_dir=tmp_path)
    other = runtime.local_mcp_platform_secret("127.0.0.1:50152", runtime_dir=tmp_path)

    assert first == repeated
    assert first != other
    secret_paths = sorted(tmp_path.glob("*.secret"))
    assert len(secret_paths) == 2
    assert all(stat.S_IMODE(path.stat().st_mode) == 0o600 for path in secret_paths)


def _create_runtime_secret(runtime_dir: str, barrier: object) -> None:
    from contextunity.cli.local.mcp_brain_runtime import local_mcp_platform_secret

    wait = getattr(barrier, "wait")
    wait(timeout=5)
    _ = local_mcp_platform_secret("127.0.0.1:50151", runtime_dir=Path(runtime_dir))


def test_concurrent_first_use_creates_one_private_runtime_secret(tmp_path: Path) -> None:
    runtime_dir = tmp_path / "runtime"
    context = multiprocessing.get_context("fork")
    barrier = context.Barrier(3)
    processes = [context.Process(target=_create_runtime_secret, args=(str(runtime_dir), barrier)) for _ in range(2)]
    for process in processes:
        process.start()
    barrier.wait(timeout=5)
    for process in processes:
        process.join(timeout=10)

    assert [process.exitcode for process in processes] == [0, 0]
    assert stat.S_IMODE(runtime_dir.stat().st_mode) == 0o700
    secrets = list(runtime_dir.glob("*.secret"))
    assert len(secrets) == 1
    assert stat.S_IMODE(secrets[0].stat().st_mode) == 0o600


def test_local_mcp_platform_secret_rejects_symlink_target(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime
    from contextunity.cli.local import mcp_brain_state

    target = tmp_path / "target"
    target.write_text("x" * 64, encoding="utf-8")
    secret = tmp_path / f"mcp-brain-{mcp_brain_state.endpoint_slug('127.0.0.1:50151')}.secret"
    secret.symlink_to(target)

    with pytest.raises(OSError):
        runtime.local_mcp_platform_secret("127.0.0.1:50151", runtime_dir=tmp_path)


def test_secure_runtime_directory_rejects_symlink_and_insecure_mode(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime_files

    private_dir = tmp_path / "private"
    private_dir.mkdir(mode=0o755)
    with pytest.raises(RuntimeError, match="not private"):
        mcp_brain_runtime_files.ensure_secure_runtime_dir(private_dir)
    assert stat.S_IMODE(private_dir.stat().st_mode) == 0o755
    private_dir.chmod(0o700)

    target = tmp_path / "target"
    target.mkdir(mode=0o700)
    symlink = tmp_path / "runtime-link"
    symlink.symlink_to(target, target_is_directory=True)

    with pytest.raises(RuntimeError, match="not a real directory"):
        mcp_brain_runtime_files.ensure_secure_runtime_dir(symlink)

    intermediate = tmp_path / "intermediate"
    intermediate.symlink_to(target, target_is_directory=True)
    with pytest.raises(RuntimeError, match="not a real directory"):
        mcp_brain_runtime_files.ensure_secure_runtime_dir(intermediate / "runtime")

    monkeypatch.setattr(mcp_brain_runtime_files.os, "getuid", lambda: private_dir.stat().st_uid + 1)
    with pytest.raises(RuntimeError, match="not owned by the current user"):
        mcp_brain_runtime_files.ensure_secure_runtime_dir(private_dir)


def test_runtime_lock_is_private_and_does_not_follow_symlinks(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_runtime_files

    runtime_dir = tmp_path / "runtime"
    lock_path = runtime_dir / "brain.lock"
    with mcp_brain_runtime_files.RuntimeLock(lock_path):
        assert stat.S_IMODE(lock_path.stat().st_mode) == 0o600

    victim = tmp_path / "victim.lock"
    victim.write_text("unchanged")
    symlink = runtime_dir / "linked.lock"
    symlink.symlink_to(victim)

    with pytest.raises(OSError):
        with mcp_brain_runtime_files.RuntimeLock(symlink):
            raise AssertionError("symlink-backed lock must not open")

    assert victim.read_text() == "unchanged"


def test_runtime_log_is_private_and_does_not_follow_symlinks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_process

    process = _OwnedProcess(7201)
    monkeypatch.setattr(mcp_brain_process, "build_service_env", lambda **_kwargs: {})
    monkeypatch.setattr(mcp_brain_process.subprocess, "Popen", lambda *_args, **_kwargs: process)

    runtime_dir = tmp_path / "runtime"
    log_path = runtime_dir / "brain.log"
    assert mcp_brain_process.start_brain(log_path, workspace_root=tmp_path) is process
    assert stat.S_IMODE(log_path.stat().st_mode) == 0o600

    victim = tmp_path / "victim.log"
    victim.write_text("unchanged")
    symlink = runtime_dir / "linked.log"
    symlink.symlink_to(victim)

    with pytest.raises(OSError):
        mcp_brain_process.start_brain(symlink, workspace_root=tmp_path)

    assert victim.read_text() == "unchanged"


def test_runtime_state_is_private_and_replaces_symlink_without_following_it(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    victim = tmp_path / "victim.json"
    victim.write_text("unchanged")
    state_path = runtime_dir / "brain.json"
    state_path.symlink_to(victim)
    state = mcp_brain_contract.RuntimeState(
        schema=2,
        endpoint="127.0.0.1:50151",
        fingerprint="current",
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=7201,
        process_identity="proc-7201",
        leases={},
        lease_sequence=0,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )

    mcp_brain_state.write_state(state_path, state)

    assert not state_path.is_symlink()
    assert stat.S_IMODE(state_path.stat().st_mode) == 0o600
    assert victim.read_text() == "unchanged"


@pytest.mark.parametrize("state_payload", [None, "not-json"])
def test_final_owner_reaps_exact_process_when_state_is_missing_or_corrupt(
    tmp_path: Path,
    state_payload: str | None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_process
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    if state_payload is not None:
        tmp_path.mkdir(mode=0o700, exist_ok=True)
        state_path.write_text(state_payload)
        state_path.chmod(0o600)
    lease = runtime.BrainLease(
        endpoint=endpoint,
        lease_id="owner",
        runtime_dir=tmp_path,
        started=True,
        _owned_process=process,
        _owned_process_identity="owned-process",
    )

    original_wait = process.wait

    def short_wait(timeout: float | None = None) -> int:
        _ = timeout
        return original_wait(timeout=0.2)

    def missing_process_identity(_pid: int) -> None:
        return None

    monkeypatch.setattr(mcp_brain_process, "process_identity", missing_process_identity)
    monkeypatch.setattr(process, "wait", short_wait)
    try:
        if state_payload is None:
            lease.release()
        else:
            with pytest.raises(RuntimeError, match="runtime state is invalid"):
                lease.release()
            assert state_path.read_text(encoding="utf-8") == state_payload

        assert process.returncode == -signal.SIGTERM
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)


def test_transient_unreachable_managed_brain_with_live_leases_is_not_replaced(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import (
        mcp_brain_contract,
        mcp_brain_process,
        mcp_brain_state,
    )
    from contextunity.cli.local import (
        mcp_brain_runtime as runtime,
    )

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    current_document_contract = mcp_brain_contract.runtime_fingerprint()
    state = mcp_brain_contract.RuntimeState(
        schema=2,
        endpoint=endpoint,
        fingerprint=current_document_contract,
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=7203,
        process_identity="proc-7203",
        leases={
            "live": {
                "pid": 7204,
                "process_identity": "proc-7204",
                "write_contract": current_document_contract,
                "worker_contract": mcp_brain_contract.local_mcp_forge_worker_fingerprint(),
                "client_name": "pytest",
                "acquired_order": 1,
            }
        },
        lease_sequence=1,
        operational_profile={
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    mcp_brain_state.write_state(state_path, state)
    stops: list[int] = []
    monkeypatch.setattr(mcp_brain_contract, "runtime_fingerprint", lambda: current_document_contract)
    monkeypatch.setattr(mcp_brain_state, "process_identity", lambda pid: f"proc-{pid}")
    monkeypatch.setattr(runtime, "check_endpoint_reachable", lambda _endpoint: (False, "down"))
    monkeypatch.setattr(mcp_brain_process, "stop_managed_process", lambda pid, _identity: stops.append(pid))

    def reject_start(_log_path: Path, **_kwargs: object) -> _OwnedProcess:
        raise AssertionError("an unreachable managed Brain with live leases must not be replaced")

    monkeypatch.setattr(mcp_brain_process, "start_brain", reject_start)

    with pytest.raises(RuntimeError, match="temporarily unreachable.*active borrowers"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert stops == []
    assert mcp_brain_state.read_state(state_path) == state


def test_non_linux_runtime_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    monkeypatch.setattr(runtime._runtime_files.sys, "platform", "darwin")

    with pytest.raises(RuntimeError, match="supported only on Linux"):
        runtime.acquire_brain_lease("127.0.0.1:50151", runtime_dir=tmp_path, workspace_root=tmp_path)


def test_cli_config_uses_stable_temp_runtime_dir_when_xdg_differs(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli import config as cli_config

    runtime_base = tmp_path / "xdg-runtime"
    runtime_base.mkdir(mode=0o700)
    shared_base = tmp_path / "shared-temp"
    shared_base.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_base))
    monkeypatch.delenv("CU_FORGE_MCP_RUNTIME_BASE_DIR", raising=False)
    monkeypatch.setattr(cli_config.tempfile, "gettempdir", lambda: str(shared_base))

    config = cli_config.CliConfig()

    assert config.forge.mcp_runtime_base_dir == shared_base
    assert config.forge.mcp_brain_runtime_dir.parent == shared_base
