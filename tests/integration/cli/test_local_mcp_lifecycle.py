"""Cross-process lifecycle evidence for the public local MCP CLI."""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.forge_mcp


def _process_identity_is_current(identity: str) -> bool:
    """Return whether an exact PID/start-time process identity remains live."""
    from contextunity.cli.local.mcp_brain_state import process_identity

    pid_text, separator, _start_time = identity.partition(":")
    return separator == ":" and pid_text.isdecimal() and process_identity(int(pid_text)) == identity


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
    from contextunity.cli.local.mcp_brain_state import process_identity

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
            identity = process_identity(pid)
            if identity is not None:
                children["docs worker"] = identity
        elif "--supervised-stdio-fd=" in command:
            identity = process_identity(pid)
            if identity is not None:
                children["Forge MCP"] = identity
    return children


def _all_managed_stdio_child_identities(*, lease_id: str, state_path: Path) -> set[str]:
    """Return every live process carrying the lease-bound MCP child markers."""
    from contextunity.cli.local.mcp_brain_state import process_identity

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
        identity = process_identity(int(pid_text))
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
    try:
        if process.poll() is None:
            process.terminate()
        try:
            _ = process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            _ = process.wait(timeout=2)
    finally:
        for stream in (process.stdin, process.stdout, process.stderr):
            if stream is not None:
                stream.close()


@pytest.mark.integration
def test_stdio_mcp_sessions_share_persisted_document_authority_and_reap_children(tmp_path: Path) -> None:
    """A live writer keeps its SQLite-bound lease and rejects a mismatched borrower."""
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path
    from contextunity.cli.local.mcp_brain_state import managed_process_is_current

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
            "CU_PLATFORM_SECRET": "inherited-platform-secret",
            "CU_PROJECT_SECRET": "inherited-project-secret",
            "FORGE_DOCS_SERVICE_BEARER": "inherited-docs-token",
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
        assert managed_process_is_current(runtime_state)
        lease_ids = tuple(runtime_state["leases"])
        assert len(lease_ids) == 1
        child_identities = _wait_for_managed_stdio_children(lease_id=lease_ids[0], state_path=state_path)
        assert child_identities.keys() == {"Forge MCP", "docs worker"}
        forge_environment = _process_environment(child_identities["Forge MCP"])
        worker_environment = _process_environment(child_identities["docs worker"])
        assert all(
            environment["MONOREPO_ROOT"] == str(invocation_root)
            for environment in (forge_environment, worker_environment)
        )
        for environment in (forge_environment, worker_environment):
            assert "CU_PLATFORM_SECRET" not in environment
            assert "CU_PROJECT_SECRET" not in environment
            assert environment.get("FORGE_DOCS_SERVICE_BEARER") != "inherited-docs-token"
        assert "FORGE_DOCS_READ_BEARER" in forge_environment
        assert "FORGE_DOCS_READ_BEARER" not in worker_environment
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
            _terminate_launcher_boundedly(second)
    finally:
        _terminate_launcher_boundedly(first)
        try:
            assert first.poll() is not None
            assert brain_identity is not None
            assert not _process_identity_is_current(brain_identity)
            assert not state_path.exists()
            assert child_identities
            assert all(not _process_identity_is_current(identity) for identity in child_identities.values())
        finally:
            if brain_identity is not None:
                _terminate_process_identity_boundedly(brain_identity)
            for identity in child_identities.values():
                _terminate_process_identity_boundedly(identity)
    assert ambient_sentinel.read_text(encoding="utf-8") == "ambient-cache"
    assert tuple(ambient_cache.iterdir()) == (ambient_sentinel,)


@pytest.mark.integration
def test_platform_brain_and_forge_mcp_run_in_parallel_with_isolated_lifecycles(tmp_path: Path) -> None:
    """Stopping managed MCP children must not stop or reuse the platform Brain."""
    from contextunity.cli.local.mcp_brain_runtime import runtime_state_path
    from contextunity.cli.local.mcp_brain_state import process_identity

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
        platform_identity = process_identity(platform.pid)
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
        child_identities = _wait_for_managed_stdio_children(lease_id=lease_ids[0], state_path=state_path)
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
        if mcp is not None:
            _terminate_launcher_boundedly(mcp)
        if managed_identity is not None:
            _terminate_process_identity_boundedly(managed_identity)
        for identity in child_identities.values():
            _terminate_process_identity_boundedly(identity)
        _terminate_launcher_boundedly(platform)
