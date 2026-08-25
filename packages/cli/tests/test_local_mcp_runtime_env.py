from __future__ import annotations

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest


def _forge_document_contract_symbols_available() -> bool:
    from contextunity.forge.documentation import models

    return all(
        hasattr(models, name)
        for name in (
            "DOCUMENTATION_NORMALIZATION_PROFILE_ID",
            "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION",
        )
    )


def _disabled_secret_config() -> SimpleNamespace:
    return SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=False, url=""),
        security=SimpleNamespace(
            platform_secret="",
            project_secret="resolved-but-disabled-project-secret",
        ),
        forge=SimpleNamespace(
            mcp_port=50800,
            mcp_brain_port=50151,
            mcp_brain_read_deadline_ms=30_000,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_capacity_global=12,
            mcp_capacity_heavy=2,
            mcp_capacity_long_poll=4,
            code_map_refresh_quiet_delay_ms=300,
            code_map_refresh_max_delay_ms=2000,
            jobs_idle_poll_ms=100,
            code_map_cache_reuse_enabled=False,
        ),
    )


def _seed_inherited_credentials(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    monkeypatch.setenv("CU_PLATFORM_SECRET", "inherited-platform-secret")
    monkeypatch.setenv("CU_PROJECT_SECRET", "inherited-project-secret")
    monkeypatch.setenv("FORGE_DOCS_SERVICE_BEARER", "bounded-docs-token")
    return dict(os.environ)


def _process_identity(pid: int) -> str | None:
    """Return the Linux PID/start-time identity; only confirmed exit returns None."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except FileNotFoundError:
        return None
    except ProcessLookupError:
        return None
    except OSError as error:
        raise RuntimeError(f"cannot read immutable identity for PID {pid}") from error
    _head, separator, tail = stat.rpartition(")")
    if not separator:
        raise RuntimeError(f"malformed immutable identity for PID {pid}")
    fields = tail.split()
    if len(fields) <= 19:
        raise RuntimeError(f"malformed immutable identity for PID {pid}")
    return f"{pid}:{fields[19]}"


def _process_identity_is_current(identity: str) -> bool:
    """Return whether an exact PID/start-time process identity remains live."""
    pid_text, separator, _start_time = identity.partition(":")
    return separator == ":" and pid_text.isdecimal() and _process_identity(int(pid_text)) == identity


def _process_listens_on_port(identity: str, port: int) -> bool:
    """Return whether the exact process identity owns a loopback LISTEN socket."""
    if not _process_identity_is_current(identity):
        return False
    pid = int(identity.partition(":")[0])
    socket_inodes: set[str] = set()
    for table in (Path("/proc/net/tcp"), Path("/proc/net/tcp6")):
        for line in table.read_text().splitlines()[1:]:
            fields = line.split()
            if len(fields) > 9 and int(fields[1].partition(":")[2], 16) == port and fields[3] == "0A":
                socket_inodes.add(fields[9])
    for descriptor in Path(f"/proc/{pid}/fd").iterdir():
        try:
            target = descriptor.readlink()
        except FileNotFoundError:
            return False
        if str(target).startswith("socket:[") and str(target)[8:-1] in socket_inodes:
            return _process_identity_is_current(identity)
    return False


def _process_environment(identity: str) -> dict[str, str]:
    assert _process_identity_is_current(identity)
    pid = int(identity.partition(":")[0])
    entries = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    environment = {
        key.decode(): value.decode()
        for entry in entries
        if entry and b"=" in entry
        for key, value in (entry.split(b"=", 1),)
    }
    assert _process_identity_is_current(identity)
    return environment


def _managed_stdio_child_identities(*, lease_id: str, state_path: Path) -> dict[str, str]:
    """Return lease-bound child identities discovered from ps plus /proc evidence."""
    output = subprocess.check_output(["ps", "eww", "-eo", "pid=,args="], text=True)
    children: dict[str, str] = {}
    for line in output.splitlines():
        pid_text, _, command = line.strip().partition(" ")
        if not pid_text.isdecimal():
            continue
        pid = int(pid_text)
        if f"CU_FORGE_LOCAL_MCP_LEASE_ID={lease_id}" not in command:
            continue
        if f"CU_FORGE_LOCAL_MCP_RUNTIME_STATE={state_path}" not in command:
            continue
        if "contextunity.cli.local.forge_jobs_worker" in command:
            identity = _process_identity(pid)
            if identity is not None:
                children["docs worker"] = identity
        elif "--supervised-stdio-fd=" in command:
            identity = _process_identity(pid)
            if identity is not None:
                children["Forge MCP"] = identity
    return children


def _all_managed_stdio_child_identities(*, lease_id: str, state_path: Path) -> set[str]:
    """Return every live process carrying the lease-bound MCP child markers."""
    output = subprocess.check_output(["ps", "eww", "-eo", "pid=,args="], text=True)
    identities: set[str] = set()
    for line in output.splitlines():
        pid_text, _, command = line.strip().partition(" ")
        if not pid_text.isdecimal():
            continue
        if f"CU_FORGE_LOCAL_MCP_LEASE_ID={lease_id}" not in command:
            continue
        if f"CU_FORGE_LOCAL_MCP_RUNTIME_STATE={state_path}" not in command:
            continue
        identity = _process_identity(int(pid_text))
        if identity is not None:
            identities.add(identity)
    return identities


def _wait_for_managed_stdio_children(*, lease_id: str, state_path: Path) -> dict[str, str]:
    """Require immutable identities for both discovered lease-bound child roles."""
    deadline = time.monotonic() + 20
    last_identity_error: OSError | RuntimeError | None = None
    while time.monotonic() < deadline:
        try:
            children = _managed_stdio_child_identities(lease_id=lease_id, state_path=state_path)
        except (OSError, RuntimeError) as error:
            last_identity_error = error
            time.sleep(0.05)
            continue
        if children.keys() == {"Forge MCP", "docs worker"}:
            return children
        time.sleep(0.05)
    detail = f": {last_identity_error}" if last_identity_error is not None else ""
    pytest.fail(f"timed out capturing immutable identities for lease-bound child roles{detail}")


def _wait_for_port(port: int, *, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as probe:
            probe.settimeout(0.2)
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.05)
    pytest.fail(f"timed out waiting for loopback port {port}")


@pytest.mark.parametrize(
    "identity_error",
    [OSError("transient proc read failure"), RuntimeError("malformed immutable identity for PID 123")],
)
def test_managed_stdio_child_identity_discovery_retries_then_fails_without_identity(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    identity_error: OSError | RuntimeError,
) -> None:
    """A ps-discovered role never becomes a successful None-identity observation."""
    module = sys.modules[__name__]
    calls = iter((0.0, 0.0, 20.0))
    monkeypatch.setattr(module.time, "monotonic", lambda: next(calls))
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(
        module,
        "_managed_stdio_child_identities",
        lambda **_kwargs: (_ for _ in ()).throw(identity_error),
    )

    with pytest.raises(pytest.fail.Exception, match="immutable identities"):
        _wait_for_managed_stdio_children(lease_id="lease", state_path=tmp_path / "state.json")


def _terminate_process_identity_boundedly(identity: str) -> None:
    """Use TERM then KILL only while the original detached child remains current."""
    pid_text, separator, _start_time = identity.partition(":")
    if separator != ":" or not pid_text.isdecimal():
        return
    pid = int(pid_text)
    if not _process_identity_is_current(identity):
        return
    os.kill(pid, signal.SIGTERM)
    deadline = time.monotonic() + 5
    while _process_identity_is_current(identity) and time.monotonic() < deadline:
        time.sleep(0.05)
    if _process_identity_is_current(identity):
        os.kill(pid, signal.SIGKILL)
        deadline = time.monotonic() + 2
        while _process_identity_is_current(identity) and time.monotonic() < deadline:
            time.sleep(0.05)


def _terminate_launcher_boundedly(process: subprocess.Popen[bytes]) -> None:
    """Stop and reap the test-owned launcher without relying on pytest teardown."""
    if process.poll() is None:
        process.terminate()
    try:
        _ = process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        process.kill()
        _ = process.wait(timeout=2)


def test_process_identity_proof_rejects_reused_pid(monkeypatch: pytest.MonkeyPatch) -> None:
    """A live replacement with the same PID must not satisfy shutdown proof."""

    def replacement_identity(pid: int) -> str:
        return f"{pid}:replacement-start"

    monkeypatch.setattr(sys.modules[__name__], "_process_identity", replacement_identity)

    assert not _process_identity_is_current("123:original-start")


def test_dedicated_local_mcp_disables_shared_redis_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The SQLite-owned MCP slice must start when shared Redis is absent."""
    config = SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=True, url="redis://localhost:6379/0"),
        security=SimpleNamespace(platform_secret="local-platform-secret", project_secret=""),
        forge=SimpleNamespace(
            mcp_brain_port=50151,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_capacity_global=12,
            mcp_capacity_heavy=2,
            mcp_capacity_long_poll=4,
            code_map_refresh_quiet_delay_ms=300,
            code_map_refresh_max_delay_ms=2000,
            jobs_idle_poll_ms=100,
            code_map_cache_reuse_enabled=False,
        ),
    )
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    workspace_root = Path("/canonical/contextunity-worktree")
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.resolve_local_mcp_workspace_root",
        lambda: workspace_root,
    )

    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    overrides = build_mcp_runtime_env_overrides(workspace_root=workspace_root)

    assert overrides["REDIS_ENABLED"] == "0"
    assert overrides["REDIS_URL"] == ""
    assert overrides["CU_BRAIN_GRPC_URL"] == "127.0.0.1:50151"
    assert overrides["CU_FORGE_MCP_CAPACITY_GLOBAL"] == "12"
    assert overrides["CU_FORGE_MCP_CAPACITY_HEAVY"] == "2"
    assert overrides["CU_FORGE_MCP_CAPACITY_LONG_POLL"] == "4"
    assert overrides["CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS"] == "300"
    assert overrides["CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS"] == "2000"
    assert overrides["CU_FORGE_JOBS_IDLE_POLL_MS"] == "100"
    assert overrides["CU_FORGE_MCP_RUNTIME_DIR"] == "/tmp/contextunity-test-mcp-runtime"
    assert overrides["MONOREPO_ROOT"] == str(workspace_root)
    assert overrides["FORGE_WORKSPACE_ROOT"] == str(workspace_root)
    assert "CU_BRAIN_EMBEDDING_ENRICHMENT_ENABLED" not in overrides


def test_dedicated_local_mcp_worktree_overrides_configured_forge_monorepo_root(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The validated invocation root wins over Forge's configured containment root."""
    config = SimpleNamespace(
        shield=SimpleNamespace(enabled=False, url=""),
        redis=SimpleNamespace(enabled=False, url=""),
        security=SimpleNamespace(platform_secret="local-platform-secret", project_secret=""),
        forge=SimpleNamespace(
            mcp_brain_port=50151,
            mcp_brain_runtime_dir=Path("/tmp/contextunity-test-mcp-runtime"),
            mcp_capacity_global=12,
            mcp_capacity_heavy=2,
            mcp_capacity_long_poll=4,
            code_map_refresh_quiet_delay_ms=300,
            code_map_refresh_max_delay_ms=2000,
            jobs_idle_poll_ms=100,
            code_map_cache_reuse_enabled=False,
        ),
    )
    workspace_root = Path("/validated/invocation-worktree")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setenv("MONOREPO_ROOT", "/configured/other-worktree")

    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    overrides = build_mcp_runtime_env_overrides(workspace_root=workspace_root)

    assert overrides["MONOREPO_ROOT"] == str(workspace_root)
    assert overrides["FORGE_WORKSPACE_ROOT"] == str(workspace_root)


def test_stdio_forge_environment_requires_validated_workspace_root() -> None:
    from contextunity.cli.local.forge import build_forge_subprocess_env

    with pytest.raises(RuntimeError, match="requires a validated Git worktree"):
        build_forge_subprocess_env(include_operator_credentials=False)


def test_local_mcp_workspace_root_requires_a_git_worktree(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import runtime_env

    monkeypatch.setattr(
        runtime_env.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=128, stdout="", stderr="not a repository"),
    )

    with pytest.raises(RuntimeError, match="readable Git worktree"):
        runtime_env.resolve_local_mcp_workspace_root()


def test_local_mcp_workspace_root_is_canonical_git_worktree(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.local import runtime_env

    workspace = tmp_path / "arbitrary-repository"
    workspace.mkdir()
    subprocess.run(["git", "init", "--quiet", str(workspace)], check=True)
    monkeypatch.chdir(workspace)

    assert runtime_env.resolve_local_mcp_workspace_root() == workspace.resolve()


def test_local_mcp_workspace_root_accepts_linked_git_worktree(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.local import runtime_env

    primary = tmp_path / "primary"
    linked = tmp_path / "linked"
    primary.mkdir()
    subprocess.run(["git", "init", "--quiet", str(primary)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(primary),
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.test",
            "commit",
            "--allow-empty",
            "-m",
            "initial",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    subprocess.run(["git", "-C", str(primary), "worktree", "add", "--detach", str(linked), "HEAD"], check=True)
    monkeypatch.chdir(linked)

    assert runtime_env.resolve_local_mcp_workspace_root() == linked.resolve()


def test_local_mcp_workspace_root_does_not_trust_contextunity_skeleton(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.local import runtime_env

    lookalike = tmp_path / "lookalike"
    (lookalike / "packages" / "cli").mkdir(parents=True)
    (lookalike / "services" / "forge").mkdir(parents=True)
    (lookalike / "pyproject.toml").touch()
    (lookalike / "packages" / "cli" / "pyproject.toml").touch()
    monkeypatch.chdir(lookalike)

    with pytest.raises(RuntimeError, match="readable Git worktree"):
        runtime_env.resolve_local_mcp_workspace_root()


@pytest.mark.parametrize(
    "stdout",
    ["true\nrelative\n/common\n", "true\n"],
)
def test_local_mcp_workspace_root_rejects_malformed_git_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    stdout: str,
) -> None:
    from contextunity.cli.local import runtime_env

    invocation = tmp_path / "invocation"
    invocation.mkdir()
    (tmp_path / "common").mkdir()
    monkeypatch.chdir(invocation)
    monkeypatch.setattr(
        runtime_env.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(returncode=0, stdout=stdout, stderr=""),
    )

    with pytest.raises(RuntimeError, match="Git worktree"):
        runtime_env.resolve_local_mcp_workspace_root()


def test_local_mcp_workspace_root_rejects_path_escaped_git_root(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.local import runtime_env

    invocation = tmp_path / "invocation"
    escaped_root = tmp_path / "escaped-root"
    common_dir = tmp_path / "common"
    for path in (invocation, escaped_root, common_dir):
        path.mkdir()
    monkeypatch.chdir(invocation)
    monkeypatch.setattr(
        runtime_env.subprocess,
        "run",
        lambda *_args, **_kwargs: SimpleNamespace(
            returncode=0,
            stdout=f"true\n{escaped_root}\n{common_dir}\n",
            stderr="",
        ),
    )

    with pytest.raises(RuntimeError, match="escaped the invocation"):
        runtime_env.resolve_local_mcp_workspace_root()


def test_local_mcp_workspace_root_rejects_unreadable_invocation_before_git(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from contextunity.cli.local import runtime_env

    invocation = tmp_path / "invocation"
    invocation.mkdir()
    monkeypatch.chdir(invocation)
    monkeypatch.setattr(runtime_env.os, "access", lambda _path, _mode: False)
    monkeypatch.setattr(
        runtime_env.subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("Git must not start for an unreadable invocation root"),
    )

    with pytest.raises(RuntimeError, match="readable Git worktree"):
        runtime_env.resolve_local_mcp_workspace_root()


def test_local_mcp_rejects_invalid_worktree_before_child_startup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp

    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.resolve_local_mcp_workspace_root",
        lambda: (_ for _ in ()).throw(RuntimeError("invalid worktree")),
    )
    monkeypatch.setattr(
        "contextunity.cli.local.mcp_brain_runtime.acquire_brain_lease",
        lambda *_args, **_kwargs: pytest.fail("children must not start before root validation"),
    )
    monkeypatch.setattr(mcp.subprocess, "Popen", lambda *_args, **_kwargs: pytest.fail("Popen must not run"))

    with pytest.raises(RuntimeError, match="invalid worktree"):
        mcp.run_local_mcp_stdio()


def test_http_mcp_child_clears_inherited_credentials_without_mutating_parent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import forge
    from contextunity.cli.local.runtime_env import build_mcp_runtime_env_overrides

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr("contextunity.core.operator_credentials.load_profile_token", lambda: "operator-token")
    spawned_envs: list[dict[str, str]] = []

    def capture_spawn(
        *,
        name: str,
        cmd: list[str],
        cwd: str | None,
        env: dict[str, str],
        subprocesses: dict[str, subprocess.Popen[bytes]],
        reader_tasks: dict[str, asyncio.Task[None]],
        stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Awaitable[None]],
        pass_fds: tuple[int, ...] = (),
    ) -> None:
        _ = name, cmd, cwd, subprocesses, reader_tasks, stream_output_fn, pass_fds
        spawned_envs.append(
            {
                "CU_PLATFORM_SECRET": env["CU_PLATFORM_SECRET"],
                "CU_PROJECT_SECRET": env["CU_PROJECT_SECRET"],
                "REDIS_ENABLED": env["REDIS_ENABLED"],
                "REDIS_URL": env["REDIS_URL"],
                "CU_FORGE_MCP_CAPACITY_GLOBAL": env["CU_FORGE_MCP_CAPACITY_GLOBAL"],
                "CU_FORGE_MCP_CAPACITY_HEAVY": env["CU_FORGE_MCP_CAPACITY_HEAVY"],
                "CU_FORGE_MCP_CAPACITY_LONG_POLL": env["CU_FORGE_MCP_CAPACITY_LONG_POLL"],
                "CU_FORGE_MCP_RUNTIME_DIR": env["CU_FORGE_MCP_RUNTIME_DIR"],
            }
        )

    async def stream_output(_name: str, _proc: subprocess.Popen[bytes]) -> None:
        return None

    monkeypatch.setattr(forge, "_spawn_forge_subprocess", capture_spawn)
    parent_env = _seed_inherited_credentials(monkeypatch)

    forge.start_forge_mcp_service(
        mode="embedded",
        env_overrides=build_mcp_runtime_env_overrides(),
        subprocesses={},
        reader_tasks={},
        stream_output_fn=stream_output,
        start_worker=False,
    )

    assert len(spawned_envs) == 1
    assert spawned_envs[0]["CU_PLATFORM_SECRET"] == ""
    assert spawned_envs[0]["CU_PROJECT_SECRET"] == ""
    assert spawned_envs[0]["REDIS_ENABLED"] == "0"
    assert spawned_envs[0]["REDIS_URL"] == ""
    assert spawned_envs[0]["CU_FORGE_MCP_CAPACITY_GLOBAL"] == "12"
    assert spawned_envs[0]["CU_FORGE_MCP_CAPACITY_HEAVY"] == "2"
    assert spawned_envs[0]["CU_FORGE_MCP_CAPACITY_LONG_POLL"] == "4"
    assert spawned_envs[0]["CU_FORGE_MCP_RUNTIME_DIR"] == "/tmp/contextunity-test-mcp-runtime"
    assert dict(os.environ) == parent_env


def test_stdio_mcp_children_confine_runtime_platform_secret_and_restore_parent_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=True, url="redis://localhost:6379/0")
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr("contextunity.core.operator_credentials.load_profile_token", lambda: "operator-token")

    released: list[bool] = []
    lease = SimpleNamespace(
        lease_id="read-only-lease",
        write_enabled=True,
        worker_contract=f"sha256:{'a' * 64}",
        runtime_alive=lambda: True,
        release=lambda: released.append(True),
    )

    acquired_overrides: dict[str, str] | None = None

    def acquire_lease(
        _endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path,
        brain_env_overrides: dict[str, str],
    ) -> SimpleNamespace:
        nonlocal acquired_overrides
        assert runtime_dir == config.forge.mcp_brain_runtime_dir
        assert workspace_root == Path.cwd().resolve()
        acquired_overrides = brain_env_overrides
        return lease

    def build_command(_service: str) -> tuple[list[str], None]:
        return ["forge-mcp"], None

    monkeypatch.setattr("contextunity.cli.local.mcp_brain_runtime.acquire_brain_lease", acquire_lease)
    monkeypatch.setattr(
        mcp_brain_runtime,
        "runtime_operational_env",
        lambda *_args, **_kwargs: {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
            "CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS": "300",
            "CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS": "2000",
            "CU_FORGE_JOBS_IDLE_POLL_MS": "100",
            "CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED": "0",
        },
    )
    child_envs: list[dict[str, str]] = []
    worker_envs: list[dict[str, str]] = []
    monkeypatch.setattr(
        mcp,
        "_start_docs_worker",
        lambda env, **_kwargs: worker_envs.append(dict(env)) or (SimpleNamespace(poll=lambda: 0), "active"),
    )
    worker_cleanup: list[object] = []
    monkeypatch.setattr(mcp, "_terminate_docs_worker", worker_cleanup.append)

    def capture_run(
        _args: list[str],
        *,
        cwd: str | None,
        env: dict[str, str],
        docs_worker: object,
        embedding_thread: object,
        runtime_alive: Callable[[], bool],
        pass_fds: tuple[int, ...],
    ) -> NoReturn:
        _ = cwd, docs_worker, embedding_thread, runtime_alive
        assert pass_fds
        child_envs.append(dict(env))
        raise RuntimeError("simulated Forge MCP launch failure")

    monkeypatch.setattr(mcp, "_run_forge_with_supervision", capture_run)
    parent_env = _seed_inherited_credentials(monkeypatch)

    with pytest.raises(RuntimeError, match="simulated Forge MCP launch failure"):
        mcp.run_local_mcp_stdio()

    assert released == [True]
    assert len(child_envs) == 1
    assert len(worker_envs) == 1
    assert len(worker_cleanup) == 1
    assert acquired_overrides is not None
    runtime_secret = acquired_overrides["CU_PLATFORM_SECRET"]
    assert "CU_PLATFORM_SECRET" not in child_envs[0]
    assert "CU_PLATFORM_SECRET" not in worker_envs[0]
    assert "CU_PROJECT_SECRET" not in child_envs[0]
    assert child_envs[0]["REDIS_ENABLED"] == "0"
    assert "REDIS_URL" not in child_envs[0]
    assert child_envs[0]["CU_FORGE_MCP_CAPACITY_GLOBAL"] == "12"
    assert child_envs[0]["CU_FORGE_MCP_CAPACITY_HEAVY"] == "2"
    assert child_envs[0]["CU_FORGE_MCP_CAPACITY_LONG_POLL"] == "4"
    assert child_envs[0]["CU_FORGE_CODE_MAP_REFRESH_QUIET_DELAY_MS"] == "300"
    assert child_envs[0]["CU_FORGE_CODE_MAP_REFRESH_MAX_DELAY_MS"] == "2000"
    assert child_envs[0]["CU_FORGE_JOBS_IDLE_POLL_MS"] == "100"
    assert child_envs[0]["CU_FORGE_CODE_MAP_CACHE_REUSE_ENABLED"] == "0"
    assert child_envs[0]["CU_FORGE_MCP_RUNTIME_DIR"] == "/tmp/contextunity-test-mcp-runtime"
    assert runtime_secret
    assert acquired_overrides["CU_BRAIN_READ_BULKHEAD_DEADLINE_MS"] == "30000"
    assert dict(os.environ) == parent_env


def test_stdio_forge_and_worker_children_receive_exact_role_environments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp, mcp_brain_runtime

    config = _disabled_secret_config()
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    monkeypatch.setattr("contextunity.worker.config.reset_config", lambda: None)
    monkeypatch.setattr("contextunity.cli.local.runtime_env.local_mcp_brain_url", lambda: "brain:50151")
    workspace_root = Path("/canonical/nested/contextunity-worktree")
    monkeypatch.setattr(
        "contextunity.cli.local.runtime_env.resolve_local_mcp_workspace_root",
        lambda: workspace_root,
    )

    def runtime_secret(_endpoint: str, *, runtime_dir: Path) -> str:
        _ = runtime_dir
        return "runtime-secret"

    monkeypatch.setattr(
        "contextunity.cli.local.mcp_brain_runtime.local_mcp_platform_secret",
        runtime_secret,
    )
    lease = SimpleNamespace(
        lease_id="lease-1",
        write_enabled=True,
        worker_contract=f"sha256:{'a' * 64}",
        runtime_alive=lambda: True,
        release=lambda: None,
    )

    def acquire_lease(
        _endpoint: str,
        *,
        runtime_dir: Path,
        workspace_root: Path,
        brain_env_overrides: dict[str, str],
    ) -> SimpleNamespace:
        assert workspace_root == Path("/canonical/nested/contextunity-worktree")
        _ = runtime_dir, brain_env_overrides
        return lease

    def state_path(_endpoint: str, *, runtime_dir: Path) -> Path:
        _ = runtime_dir
        return Path("/runtime/state.json")

    monkeypatch.setattr("contextunity.cli.local.mcp_brain_runtime.acquire_brain_lease", acquire_lease)
    monkeypatch.setattr("contextunity.cli.local.mcp_brain_runtime.runtime_state_path", state_path)
    monkeypatch.setattr(
        mcp_brain_runtime,
        "runtime_operational_env",
        lambda *_args, **_kwargs: {
            "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
            "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
            "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        },
    )

    def read_bearer(*, platform_secret: str) -> str:
        _ = platform_secret
        return "reader"

    def write_bearer(*, platform_secret: str) -> str:
        _ = platform_secret
        return "writer"

    def restart_delay(_bearer: str) -> float:
        return 86_100.0

    def service_command(_service: str) -> tuple[list[str], None]:
        return ["forge-mcp"], None

    monkeypatch.setattr(mcp, "mint_local_forge_docs_read_bearer", read_bearer)
    monkeypatch.setattr(mcp, "mint_local_forge_docs_service_bearer", write_bearer)
    monkeypatch.setattr(mcp, "_credential_restart_delay", restart_delay)
    canonical_runtime = {
        "PATH": "/usr/bin",
        "CU_BRAIN_GRPC_URL": "brain:50151",
        "CU_BRAIN_SQLITE_PATH": "/runtime/brain.sqlite3",
        "CU_CONTEXTUNITY_CONFIG_FILE": "/runtime/contextunity.yml",
        "CU_FORGE_MCP_RUNTIME_DIR": "/runtime/mcp",
        "CU_FORGE_MCP_CAPACITY_GLOBAL": "12",
        "CU_FORGE_MCP_CAPACITY_HEAVY": "2",
        "CU_FORGE_MCP_CAPACITY_LONG_POLL": "4",
        "MONOREPO_ROOT": "/canonical/nested/contextunity-worktree",
        "FORGE_WORKSPACE_ROOT": "/canonical/nested/contextunity-worktree",
    }

    def build_env(
        *,
        mode: str = "subprocess",
        env_overrides: dict[str, str] | None = None,
        include_operator_credentials: bool = True,
        workspace_root: Path | None = None,
    ) -> dict[str, str]:
        assert workspace_root == Path("/canonical/nested/contextunity-worktree")
        _ = mode, env_overrides, include_operator_credentials
        return canonical_runtime

    monkeypatch.setattr(mcp, "build_forge_subprocess_env", build_env)
    for name in (
        "ARBITRARY_SECRET",
        "AWS_SECRET_ACCESS_KEY",
        "CU_FORGE_BOOTSTRAP_BEARER",
        "CU_OPERATOR_CREDENTIALS",
        "CU_PLATFORM_SECRET",
        "CU_PROJECT_SECRET",
        "OPENAI_API_KEY",
    ):
        monkeypatch.setenv(name, f"ambient-{name}")
    parent_env = dict(os.environ)

    child_envs: dict[str, dict[str, str]] = {}

    def capture_worker(env: dict[str, str], *, workspace_root: Path) -> tuple[SimpleNamespace, str]:
        assert workspace_root == Path("/canonical/nested/contextunity-worktree")
        child_envs["worker"] = dict(env)
        return SimpleNamespace(poll=lambda: 0), "active"

    monkeypatch.setattr(mcp, "_start_docs_worker", capture_worker)
    worker_cleanup: list[object] = []
    monkeypatch.setattr(mcp, "_terminate_docs_worker", worker_cleanup.append)

    def capture_forge(
        _args: list[str],
        *,
        env: dict[str, str],
        **_kwargs: object,
    ) -> int:
        assert _kwargs["cwd"] == "/canonical/nested/contextunity-worktree"
        child_envs["forge"] = dict(env)
        return 0

    monkeypatch.setattr(mcp, "_run_forge_with_supervision", capture_forge)

    assert mcp.run_local_mcp_stdio() == 0
    lease_fields = {
        "CU_FORGE_LOCAL_MCP_LEASE_ID": "lease-1",
        "CU_FORGE_LOCAL_MCP_RUNTIME_STATE": "/runtime/state.json",
        "CU_FORGE_LOCAL_MCP_WRITE_ENABLED": "1",
    }
    assert child_envs["forge"] == {
        **canonical_runtime,
        **lease_fields,
        "FORGE_DOCS_READ_BEARER": "reader",
        "FORGE_DOCS_SERVICE_BEARER": "writer",
    }
    assert child_envs["worker"] == {
        **canonical_runtime,
        **lease_fields,
        "FORGE_DOCS_SERVICE_BEARER": "writer",
        "CU_FORGE_LOCAL_MCP_WORKER_CONTRACT": f"sha256:{'a' * 64}",
    }
    assert len(worker_cleanup) == 1
    assert dict(os.environ) == parent_env


@pytest.mark.skipif(
    not _forge_document_contract_symbols_available(),
    reason="Forge writer-owned document contract symbols are unavailable",
)
def test_stdio_mcp_sessions_share_persisted_document_authority_and_reap_children(
    tmp_path: Path,
) -> None:
    """A live writer keeps its SQLite-bound lease and rejects a mismatched borrower."""
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    runtime_base = tmp_path / "runtime"
    config_path = tmp_path / "contextunity.yml"
    home_dir = tmp_path / "home"
    ambient_cache = tmp_path / "ambient-cache"
    workspace_cache = tmp_path / "workspace-cache"
    home_dir.mkdir()
    ambient_cache.mkdir()
    ambient_sentinel = ambient_cache / "must-remain-untouched"
    ambient_sentinel.write_text("ambient-cache", encoding="utf-8")
    configured_root = tmp_path / "configured-other-worktree"
    configured_root.mkdir()
    invocation_root = Path.cwd().resolve()
    endpoint = f"127.0.0.1:{port}"
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_base / f"contextunity-{os.getuid()}")

    def launch(sqlite_path: Path) -> subprocess.Popen[bytes]:
        config_path.write_text(
            "forge:\n"
            f"  mcp_brain_port: {port}\n"
            f"  mcp_runtime_base_dir: {runtime_base}\n"
            f"  mcp_brain_sqlite_path: {sqlite_path}\n"
        )
        env = os.environ | {
            "CU_CONTEXTUNITY_CONFIG_FILE": str(config_path),
            "CU_BRAIN_SQLITE_PATH": str(sqlite_path),
            "FORGE_WORKSPACE_CACHE_ROOT": str(workspace_cache),
            "HOME": str(home_dir),
            "XDG_CACHE_HOME": str(ambient_cache),
            "MONOREPO_ROOT": str(configured_root),
            "UV_CACHE_DIR": "/tmp/contextunity-uv-cache",
        }
        return subprocess.Popen(
            [sys.executable, "-c", "from contextunity.cli.main import app; app()", "local", "mcp"],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )

    brain_identity: str | None = None
    child_identities: dict[str, str] = {}
    first = launch(tmp_path / "first.sqlite3")
    try:
        deadline = time.monotonic() + 20
        while not state_path.exists() and first.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert first.poll() is None
        assert state_path.exists()
        runtime_state = json.loads(state_path.read_text())
        brain_identity = runtime_state["process_identity"]
        assert isinstance(brain_identity, str)
        lease_ids = tuple(runtime_state["leases"])
        assert len(lease_ids) == 1
        child_identities = _wait_for_managed_stdio_children(
            lease_id=lease_ids[0],
            state_path=state_path,
        )
        assert child_identities.keys() == {"Forge MCP", "docs worker"}
        assert all(
            _process_environment(identity)["MONOREPO_ROOT"] == str(invocation_root)
            for identity in child_identities.values()
        )
        assert all(
            identity.partition(":")[0].isdecimal() and identity.partition(":")[2]
            for identity in child_identities.values()
        )

        second = launch(tmp_path / "second.sqlite3")
        try:
            deadline = time.monotonic() + 20
            while len(json.loads(state_path.read_text())["leases"]) != 2 and time.monotonic() < deadline:
                time.sleep(0.05)
            assert second.poll() is None
            assert len(json.loads(state_path.read_text())["leases"]) == 2
        finally:
            if second.poll() is None:
                _terminate_launcher_boundedly(second)
    finally:
        _terminate_launcher_boundedly(first)
        try:
            assert first.poll() is not None
            assert brain_identity is not None
            assert not _process_identity_is_current(brain_identity)
            assert child_identities
            assert all(not _process_identity_is_current(identity) for identity in child_identities.values())
        finally:
            if brain_identity is not None:
                _terminate_process_identity_boundedly(brain_identity)
            for identity in child_identities.values():
                _terminate_process_identity_boundedly(identity)
    assert ambient_sentinel.read_text(encoding="utf-8") == "ambient-cache"
    assert tuple(ambient_cache.iterdir()) == (ambient_sentinel,)


@pytest.mark.skipif(
    not _forge_document_contract_symbols_available(),
    reason="Forge writer-owned document contract symbols are unavailable",
)
def test_platform_brain_and_forge_mcp_run_in_parallel_with_isolated_lifecycles(
    tmp_path: Path,
) -> None:
    """Stopping managed MCP children must not stop or reuse the platform Brain."""
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        platform_port = listener.getsockname()[1]
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        mcp_port = listener.getsockname()[1]

    platform_sqlite = tmp_path / "platform-brain.sqlite3"
    mcp_sqlite = tmp_path / "mcp-brain.sqlite3"
    runtime_base = tmp_path / "runtime"
    runtime_dir = runtime_base / f"contextunity-{os.getuid()}"
    endpoint = f"127.0.0.1:{mcp_port}"
    state_path = runtime_state_path(endpoint, runtime_dir=runtime_dir)
    config_path = tmp_path / "contextunity.yml"
    config_path.write_text(
        "forge:\n"
        f"  mcp_brain_port: {mcp_port}\n"
        f"  mcp_runtime_base_dir: {runtime_base}\n"
        f"  mcp_brain_sqlite_path: {mcp_sqlite}\n"
    )
    platform_script = f"""
import asyncio
from contextunity.brain.core.config import BrainConfig, set_core_config
from contextunity.brain.service.local import create_local_brain

set_core_config(BrainConfig(
    port={platform_port},
    sqlite_path={str(platform_sqlite)!r},
    shield_url="",
    embedding_enrichment={{"enabled": False}},
))

async def run():
    server = await create_local_brain()
    await server.start()
    await server.wait_for_termination()

asyncio.run(run())
"""
    base_env = os.environ | {"UV_CACHE_DIR": "/tmp/contextunity-uv-cache"}
    platform = subprocess.Popen(
        [sys.executable, "-c", platform_script],
        env=base_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    mcp: subprocess.Popen[bytes] | None = None
    managed_identity: str | None = None
    child_identities: dict[str, str] = {}
    try:
        _wait_for_port(platform_port)
        assert platform.poll() is None
        platform_identity = _process_identity(platform.pid)
        assert platform_identity is not None
        assert _process_listens_on_port(platform_identity, platform_port)
        mcp = subprocess.Popen(
            [sys.executable, "-c", "from contextunity.cli.main import app; app()", "local", "mcp"],
            env=base_env
            | {
                "CU_CONTEXTUNITY_CONFIG_FILE": str(config_path),
                "FORGE_WORKSPACE_CACHE_ROOT": str(tmp_path / "workspace-cache"),
            },
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        _wait_for_port(mcp_port)
        assert mcp.poll() is None
        assert platform.poll() is None
        deadline = time.monotonic() + 20
        while not state_path.exists() and mcp.poll() is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert state_path.exists()
        state = json.loads(state_path.read_text())
        managed_identity = state["process_identity"]
        assert isinstance(managed_identity, str)
        assert _process_identity_is_current(managed_identity)
        assert managed_identity != platform_identity
        assert _process_listens_on_port(managed_identity, mcp_port)
        assert not _process_listens_on_port(managed_identity, platform_port)
        assert not _process_listens_on_port(platform_identity, mcp_port)
        assert _process_environment(managed_identity)["CU_BRAIN_SQLITE_PATH"] == str(mcp_sqlite)
        lease_ids = tuple(state["leases"])
        assert len(lease_ids) == 1
        child_identities = _wait_for_managed_stdio_children(
            lease_id=lease_ids[0],
            state_path=state_path,
        )
        assert child_identities.keys() == {"Forge MCP", "docs worker"}
        assert len(_all_managed_stdio_child_identities(lease_id=lease_ids[0], state_path=state_path)) == 2
        assert platform_sqlite.resolve() != mcp_sqlite.resolve()
        assert platform_sqlite.exists()
        assert mcp_sqlite.exists()

        _terminate_launcher_boundedly(mcp)
        assert managed_identity is not None
        assert not _process_identity_is_current(managed_identity)
        assert all(not _process_identity_is_current(identity) for identity in child_identities.values())
        assert not _all_managed_stdio_child_identities(lease_id=lease_ids[0], state_path=state_path)
        assert platform.poll() is None
        assert _process_listens_on_port(platform_identity, platform_port)
        _wait_for_port(platform_port, timeout=2.0)
    finally:
        if mcp is not None and mcp.poll() is None:
            _terminate_launcher_boundedly(mcp)
        if managed_identity is not None:
            _terminate_process_identity_boundedly(managed_identity)
        for identity in child_identities.values():
            _terminate_process_identity_boundedly(identity)
        _terminate_launcher_boundedly(platform)


@pytest.mark.parametrize(
    ("redis_enabled", "redis_url"),
    [(False, ""), (True, "redis://localhost:6379/0")],
)
def test_mcp_brain_child_preserves_dedicated_runtime_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    redis_enabled: bool,
    redis_url: str,
) -> None:
    from contextunity.cli.local import mcp_brain_process

    config = _disabled_secret_config()
    config.redis = SimpleNamespace(enabled=redis_enabled, url=redis_url)
    monkeypatch.setattr("contextunity.cli.config.get_cli_config", lambda: config)
    monkeypatch.setattr("contextunity.cli.local.dev_mode.dev_mode_enabled", lambda: False)
    spawned: list[tuple[dict[str, str], str | None]] = []
    process = SimpleNamespace(pid=1)
    monkeypatch.setattr(
        mcp_brain_process.subprocess,
        "Popen",
        lambda *_args, env, cwd=None, **_kwargs: spawned.append((env, cwd)) or process,
    )

    assert (
        mcp_brain_process.start_brain(
            tmp_path / "brain.log",
            workspace_root=tmp_path,
            env_overrides={"CU_PLATFORM_SECRET": "private-runtime-secret"},
        )
        is process
    )
    assert spawned[0][0]["REDIS_ENABLED"] == "0"
    assert spawned[0][0]["REDIS_URL"] == ""
    assert spawned[0][0]["BRAIN_PORT"] == "50151"
    assert spawned[0][0]["MONOREPO_ROOT"] == str(tmp_path)
    assert spawned[0][0]["CU_PLATFORM_SECRET"] == "private-runtime-secret"
    assert spawned[0][1] == str(tmp_path)
