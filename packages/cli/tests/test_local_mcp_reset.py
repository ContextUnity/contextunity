"""Admission-only reset regressions for the local MCP CLI seam."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.commands import local_mcp
from contextunity.cli.local import mcp_reset
from contextunity.cli.local.mcp_brain_state import BrainRuntimeInspection
from contextunity.forge.workspace.identity import LocalWorkspace

_WORKSPACE_ID = "a" * 24


@pytest.fixture
def reset_config_caches_with_valid_idle_poll(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Isolate cached CLI and Forge config from aggregate-suite environment overrides."""
    from contextunity.cli.config import reset_cli_config
    from contextunity.forge.config import reset_config

    monkeypatch.setenv("CU_FORGE_JOBS_IDLE_POLL_MS", "50")
    reset_cli_config()
    reset_config()
    yield
    reset_config()
    reset_cli_config()


def _configure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, LocalWorkspace]:
    runtime = tmp_path / "runtime"
    runtime.mkdir(mode=0o700)
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path / "cache",
        workspace_id=_WORKSPACE_ID,
    )
    workspace.cache_dir.mkdir(mode=0o700)

    def config() -> SimpleNamespace:
        return SimpleNamespace(forge=SimpleNamespace(mcp_brain_runtime_dir=runtime))

    def inspection(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        assert runtime_dir == runtime
        return {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": str(runtime / "state.json"),
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        }

    monkeypatch.setattr(mcp_reset, "get_cli_config", config)
    monkeypatch.setattr(mcp_reset, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(mcp_reset, "local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", inspection)

    def state_path(_endpoint: str, *, runtime_dir: Path) -> Path:
        assert runtime_dir == runtime
        return runtime / "mcp-brain-0000000000000000.json"

    monkeypatch.setattr(mcp_reset, "runtime_state_path", state_path)
    return runtime, workspace


def _create_admission_state(runtime: Path) -> Path:
    admission = runtime / "mcp-admission"
    admission.mkdir(mode=0o700)
    names = {
        "profile.lock",
        "global-00.lock",
        "heavy-00.lock",
        "long-poll-00.lock",
        "snapshot-queue.lock",
        f"workspace-{_WORKSPACE_ID}.queue.lock",
        f"workspace-{_WORKSPACE_ID}.execute.lock",
        f"workspace-{_WORKSPACE_ID}.ticket-00000000000000000001-1-1-{'b' * 32}",
    }
    for name in names:
        path = admission / name
        path.write_bytes(b"")
        path.chmod(0o600)
    return admission


def _live_process_identity() -> str:
    """Return this test process's real Linux PID/start-time identity."""
    pid = os.getpid()
    _head, separator, tail = Path(f"/proc/{pid}/stat").read_text().rpartition(")")
    assert separator
    fields = tail.split()
    assert len(fields) > 19
    return f"{pid}:{fields[19]}"


def test_confirmed_reset_removes_legacy_admission_state_and_preserves_runtime_data(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_config_caches_with_valid_idle_poll: None,
) -> None:
    runtime, workspace = _configure(monkeypatch, tmp_path)
    admission = _create_admission_state(runtime)
    preserved = {
        runtime / "brain.sqlite3": b"brain",
        workspace.cache_dir / "forge-jobs.sqlite3": b"jobs",
        workspace.cache_dir / "code-map.sqlite": b"code-map",
        workspace.cache_dir / "documentation-state.json": b"documentation",
    }
    for path, content in preserved.items():
        path.write_bytes(content)

    report = mcp_reset.reset_local_mcp_state(confirmed=False)
    assert admission.is_dir()
    assert report == [
        f"delete: {admission}",
        "preserve: Brain, Forge jobs, Code Map, receipts, and documentation state",
    ]

    mcp_reset.reset_local_mcp_state(confirmed=True)

    assert not admission.exists()
    assert {path: path.read_bytes() for path in preserved} == preserved


def test_reset_cleanup_remains_bound_to_admitted_parent_after_runtime_swap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    reset_config_caches_with_valid_idle_poll: None,
) -> None:
    runtime, _workspace = _configure(monkeypatch, tmp_path)
    admission = _create_admission_state(runtime)
    moved_runtime = tmp_path / "moved-runtime"
    original_listdir = mcp_reset.os.listdir
    swapped = False

    def listdir(descriptor: int) -> list[str]:
        nonlocal swapped
        names = original_listdir(descriptor)
        if not swapped:
            swapped = True
            runtime.rename(moved_runtime)
            runtime.mkdir(mode=0o700)
            _ = _create_admission_state(runtime)
        return names

    monkeypatch.setattr(mcp_reset.os, "listdir", listdir)

    mcp_reset.reset_local_mcp_state(confirmed=True)

    assert not (moved_runtime / admission.name).exists()
    assert (runtime / admission.name).is_dir()


@pytest.mark.parametrize(
    "identity_field",
    [
        "managed",
        "borrower",
        "linked",
    ],
)
def test_reset_refuses_live_runtime_identity_without_deleting_admission_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    identity_field: str,
    reset_config_caches_with_valid_idle_poll: None,
) -> None:
    runtime, workspace = _configure(monkeypatch, tmp_path)
    admission = _create_admission_state(runtime)
    preserved = workspace.cache_dir / "code-map.sqlite"
    preserved.write_bytes(b"code-map")
    identity = _live_process_identity()
    managed_identity = identity if identity_field == "managed" else None
    borrower_identities = (identity,) if identity_field == "borrower" else ()
    linked_process_identities = (identity,) if identity_field == "linked" else ()

    def live_inspection(_endpoint: str, *, runtime_dir: Path) -> BrainRuntimeInspection:
        assert runtime_dir == runtime
        return {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": str(runtime / "state.json"),
            "validation": "valid",
            "managed_identity": managed_identity,
            "borrower_identities": borrower_identities,
            "linked_process_identities": linked_process_identities,
        }

    monkeypatch.setattr(mcp_reset, "inspect_brain_runtime", live_inspection)

    identity_groups = {
        "managed": () if managed_identity is None else (managed_identity,),
        "borrower": borrower_identities,
        "linked": linked_process_identities,
    }
    assert identity_groups[identity_field] == (identity,)
    assert sum(len(identities) for identities in identity_groups.values()) == 1

    with pytest.raises(RuntimeError, match="must be stopped"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    assert admission.is_dir()
    assert preserved.read_bytes() == b"code-map"


def test_mcp_reset_command_delegates_only_to_admission_reset(
    monkeypatch: pytest.MonkeyPatch,
    reset_config_caches_with_valid_idle_poll: None,
) -> None:
    calls: list[bool] = []
    output: list[str] = []

    def reset(*, confirmed: bool) -> list[str]:
        calls.append(confirmed)
        return ["delete: /runtime/mcp-admission"]

    def print_line(value: str) -> None:
        output.append(value)

    monkeypatch.setattr(mcp_reset, "reset_local_mcp_state", reset)
    monkeypatch.setattr(local_mcp.console, "print", print_line)

    local_mcp.local_mcp_reset_command(yes=True)

    assert calls == [True]
    assert output == ["delete: /runtime/mcp-admission"]
