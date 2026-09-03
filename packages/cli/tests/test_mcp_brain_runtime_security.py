"""Filesystem and ownership regressions for the local MCP Brain runtime."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest


class _OwnedProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.returncode: int | None = None

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.returncode = -15

    def kill(self) -> None:
        raise AssertionError("graceful termination should be sufficient")

    def wait(self, timeout: float | None = None) -> int:
        assert timeout == 5.0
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
    lock_path = runtime_dir / "mcp-brain-0000000000000000.lock"
    with mcp_brain_runtime_files.RuntimeLock(lock_path):
        assert stat.S_IMODE(lock_path.stat().st_mode) == 0o600

    victim = tmp_path / "victim.lock"
    victim.write_text("unchanged")
    symlink = runtime_dir / "mcp-brain-1111111111111111.lock"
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

    def build_service_env(**_kwargs: object) -> dict[str, str]:
        return {}

    def popen(*_args: object, **_kwargs: object) -> _OwnedProcess:
        return process

    monkeypatch.setattr(mcp_brain_process, "build_service_env", build_service_env)
    monkeypatch.setattr(mcp_brain_process.subprocess, "Popen", popen)

    runtime_dir = tmp_path / "runtime"
    log_path = runtime_dir / "mcp-brain-0000000000000000.log"
    assert mcp_brain_process.start_brain(log_path, workspace_root=tmp_path) is process
    assert stat.S_IMODE(log_path.stat().st_mode) == 0o600

    victim = tmp_path / "victim.log"
    victim.write_text("unchanged")
    symlink = runtime_dir / "mcp-brain-1111111111111111.log"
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
    state_path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=runtime_dir)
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


@pytest.mark.parametrize("payload", [b"not-json", b'{"schema": 2}'])
def test_acquire_rejects_corrupt_runtime_state_without_mutation(tmp_path: Path, payload: bytes) -> None:
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    state_path = runtime.runtime_state_path(endpoint, runtime_dir=tmp_path)
    state_path.write_bytes(payload)
    state_path.chmod(0o600)

    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        runtime.acquire_brain_lease(endpoint, runtime_dir=tmp_path, workspace_root=tmp_path)

    assert state_path.read_bytes() == payload


def test_runtime_state_publish_remains_bound_to_admitted_directory_after_parent_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_state

    runtime_dir = tmp_path / "runtime"
    moved_runtime_dir = tmp_path / "moved-runtime"
    runtime_dir.mkdir(mode=0o700)
    state_path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=runtime_dir)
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
    original_write = mcp_brain_state.os.write
    swapped = False

    def write(descriptor: int, content: bytes) -> int:
        nonlocal swapped
        written = original_write(descriptor, content)
        if not swapped:
            swapped = True
            runtime_dir.rename(moved_runtime_dir)
            runtime_dir.mkdir(mode=0o700)
        return written

    monkeypatch.setattr(mcp_brain_state.os, "write", write)

    mcp_brain_state.write_state(state_path, state)

    assert (moved_runtime_dir / state_path.name).is_file()
    assert not (runtime_dir / state_path.name).exists()


def test_lease_release_unlinks_admitted_state_not_parent_replacement(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_contract, mcp_brain_process, mcp_brain_state
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    runtime_dir = tmp_path / "runtime"
    moved_runtime_dir = tmp_path / "moved-runtime"
    runtime_dir.mkdir(mode=0o700)
    state_path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=runtime_dir)
    state = mcp_brain_contract.RuntimeState(
        schema=2,
        endpoint=endpoint,
        fingerprint="current",
        capacity={"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        pid=7201,
        process_identity="proc-7201",
        leases={
            "lease": {
                "pid": 7202,
                "process_identity": "proc-7202",
                "client_name": "pytest",
                "write_contract": "current",
                "worker_contract": "current",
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
    stopped: list[tuple[int, str]] = []

    def prune_dead_leases(_state: mcp_brain_contract.RuntimeState) -> bool:
        runtime_dir.rename(moved_runtime_dir)
        runtime_dir.mkdir(mode=0o700)
        (runtime_dir / state_path.name).write_bytes(b"attacker state")
        return False

    def stop_managed_process(pid: int, identity: str) -> None:
        stopped.append((pid, identity))

    monkeypatch.setattr(mcp_brain_state, "prune_dead_leases", prune_dead_leases)
    monkeypatch.setattr(mcp_brain_process, "stop_managed_process", stop_managed_process)

    runtime.BrainLease(endpoint=endpoint, lease_id="lease", runtime_dir=runtime_dir, started=False).release()

    assert not (moved_runtime_dir / state_path.name).exists()
    assert (runtime_dir / state_path.name).read_bytes() == b"attacker state"
    assert stopped == [(7201, "proc-7201")]


def test_acquisition_rolls_back_only_published_state_after_parent_swap_and_sync_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import (
        mcp_brain_contract,
        mcp_brain_process,
        mcp_brain_runtime_files,
        mcp_brain_state,
    )
    from contextunity.cli.local import mcp_brain_runtime as runtime

    endpoint = "127.0.0.1:50151"
    runtime_dir = tmp_path / "runtime"
    moved_runtime_dir = tmp_path / "moved-runtime"
    published_path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=runtime_dir)
    process = _OwnedProcess(7201)
    stopped: list[tuple[object, str]] = []
    original_fsync = mcp_brain_runtime_files.RuntimeDirectory.fsync
    failed = False

    def runtime_fingerprint() -> str:
        return "sha256:current"

    def worker_fingerprint() -> str:
        return "sha256:worker"

    def process_identity(pid: int) -> str:
        return f"proc-{pid}"

    def process_name(_pid: int) -> str:
        return "pytest"

    def endpoint_reachable(_endpoint: str) -> tuple[bool, str]:
        return False, "down"

    def start_brain(_log_path: Path, **_kwargs: object) -> _OwnedProcess:
        return process

    def wait_until_reachable(
        _endpoint: str,
        _process: object,
        *,
        expected_identity: str,
        log_path: Path,
    ) -> None:
        assert expected_identity == "proc-7201"
        assert log_path == published_path.with_suffix(".log")

    def stop_just_started_process(process: object, *, expected_identity: str) -> None:
        stopped.append((process, expected_identity))

    def fsync(directory: mcp_brain_runtime_files.RuntimeDirectory) -> None:
        nonlocal failed
        if not failed:
            failed = True
            runtime_dir.rename(moved_runtime_dir)
            runtime_dir.mkdir(mode=0o700)
            (runtime_dir / published_path.name).write_bytes(b"substituted state")
            raise OSError("injected directory sync failure")
        original_fsync(directory)

    monkeypatch.setattr(mcp_brain_contract, "runtime_fingerprint", runtime_fingerprint)
    monkeypatch.setattr(mcp_brain_contract, "local_mcp_forge_worker_fingerprint", worker_fingerprint)
    monkeypatch.setattr(mcp_brain_state, "process_identity", process_identity)
    monkeypatch.setattr(mcp_brain_state, "process_name", process_name)
    monkeypatch.setattr(
        mcp_brain_state, "runtime_capacity_state", lambda: {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4}
    )
    monkeypatch.setattr(
        mcp_brain_state,
        "runtime_operational_profile",
        lambda: {
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    )
    monkeypatch.setattr(runtime, "check_endpoint_reachable", endpoint_reachable)
    monkeypatch.setattr(mcp_brain_process, "start_brain", start_brain)
    monkeypatch.setattr(mcp_brain_process, "wait_until_reachable", wait_until_reachable)
    monkeypatch.setattr(mcp_brain_process, "stop_just_started_process", stop_just_started_process)
    monkeypatch.setattr(mcp_brain_runtime_files.RuntimeDirectory, "fsync", fsync)

    with pytest.raises(mcp_brain_state.PublishedStateSyncError):
        runtime.acquire_brain_lease(endpoint, runtime_dir=runtime_dir, workspace_root=tmp_path)

    assert not (moved_runtime_dir / published_path.name).exists()
    assert (runtime_dir / published_path.name).read_bytes() == b"substituted state"
    assert stopped == [(process, "proc-7201")]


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

    def process_identity(pid: int) -> str:
        return f"proc-{pid}"

    def endpoint_reachable(_endpoint: str) -> tuple[bool, str]:
        return False, "down"

    def stop_managed_process(pid: int, _identity: str) -> None:
        stops.append(pid)

    monkeypatch.setattr(mcp_brain_contract, "runtime_fingerprint", lambda: current_document_contract)
    monkeypatch.setattr(mcp_brain_state, "process_identity", process_identity)
    monkeypatch.setattr(runtime, "check_endpoint_reachable", endpoint_reachable)
    monkeypatch.setattr(mcp_brain_process, "stop_managed_process", stop_managed_process)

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
    from contextunity.cli.local import mcp_brain_runtime_files

    monkeypatch.setattr(mcp_brain_runtime_files.sys, "platform", "darwin")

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
