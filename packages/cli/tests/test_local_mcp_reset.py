from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.cli.local import mcp_reset
from contextunity.forge.workspace.identity import LocalWorkspace


def _configure(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, brain: Path | None) -> None:
    runtime = tmp_path / "runtime"
    workspace = LocalWorkspace(
        root=tmp_path,
        workspace_root=tmp_path,
        cache_dir=tmp_path / "cache",
        workspace_id="workspace-1",
    )
    workspace.cache_dir.mkdir(exist_ok=True)
    forge = SimpleNamespace(
        mcp_brain_sqlite_path=brain,
        mcp_brain_runtime_dir=runtime,
    )
    monkeypatch.setattr(mcp_reset, "get_cli_config", lambda: SimpleNamespace(forge=forge))
    monkeypatch.setattr(mcp_reset, "resolve_job_workspace", lambda: workspace)
    monkeypatch.setattr(mcp_reset, "local_mcp_brain_url", lambda: "127.0.0.1:50151")
    monkeypatch.setattr(
        mcp_reset,
        "inspect_brain_runtime",
        lambda *_args, **_kwargs: {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": str(runtime / "state.json"),
            "validation": "missing",
            "managed_identity": None,
            "borrower_identities": (),
            "linked_process_identities": (),
        },
    )
    monkeypatch.setattr(mcp_reset, "is_current", lambda *_args: True)


def test_reset_is_dry_run_then_deletes_only_brain_jobs_and_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    brain = tmp_path / "isolated-brain.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    jobs = tmp_path / "cache" / "forge-jobs.sqlite3"
    code_map = tmp_path / "cache" / "code-map.sqlite"
    for main in (brain, jobs):
        main.write_bytes(b"db")
        main.with_name(f"{main.name}-wal").write_bytes(b"wal")
        main.with_name(f"{main.name}-shm").write_bytes(b"shm")
    code_map.write_bytes(b"preserve")

    report = mcp_reset.reset_local_mcp_state(confirmed=False)
    assert brain.exists() and jobs.exists() and code_map.read_bytes() == b"preserve"
    assert any(line.startswith("preserve (current)") for line in report)

    mcp_reset.reset_local_mcp_state(confirmed=True)
    assert not brain.exists() and not jobs.exists()
    assert code_map.read_bytes() == b"preserve"


def test_reset_refuses_missing_isolation_live_runtime_and_symlink(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _configure(monkeypatch, tmp_path, None)
    with pytest.raises(RuntimeError, match="explicitly configured"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)
    monkeypatch.setattr(mcp_reset, "_identity_is_live", lambda _identity: True)
    monkeypatch.setattr(
        mcp_reset,
        "inspect_brain_runtime",
        lambda *_args, **_kwargs: {
            "endpoint": "127.0.0.1:50151",
            "manifest_path": "state",
            "validation": "valid",
            "managed_identity": "1:1",
            "borrower_identities": (),
            "linked_process_identities": (),
        },
    )
    with pytest.raises(RuntimeError, match="stopped"):
        mcp_reset.reset_local_mcp_state(confirmed=True)

    _configure(monkeypatch, tmp_path, brain)
    monkeypatch.setattr(mcp_reset, "_identity_is_live", lambda _identity: False)
    target = tmp_path / "target"
    target.write_bytes(b"x")
    brain.symlink_to(target)
    with pytest.raises(RuntimeError, match="symlink"):
        mcp_reset.reset_local_mcp_state(confirmed=True)


def test_reset_missing_targets_are_idempotent_noops(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    brain = tmp_path / "isolated.sqlite3"
    _configure(monkeypatch, tmp_path, brain)

    report = mcp_reset.reset_local_mcp_state(confirmed=True)

    assert sum(line.startswith("absent:") for line in report) == 6
    assert not brain.exists()
