"""Persisted state admission contracts for the local MCP Brain runtime."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from contextunity.cli.local.mcp_brain_contract import RuntimeState


def _runtime_state(endpoint: str = "127.0.0.1:50151") -> RuntimeState:
    return {
        "schema": 2,
        "endpoint": endpoint,
        "fingerprint": "current",
        "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
        "pid": 7201,
        "process_identity": "proc-7201",
        "leases": {},
        "lease_sequence": 0,
        "operational_profile": {
            "global_limit": 12,
            "heavy_limit": 2,
            "long_poll_limit": 4,
            "code_map_refresh_quiet_delay_ms": 300,
            "code_map_refresh_max_delay_ms": 2000,
            "jobs_idle_poll_ms": 100,
            "code_map_cache_reuse_enabled": False,
        },
    }


def test_read_state_rejects_malformed_and_oversized_manifests_without_rewrite(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_state

    path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    path.write_text("{", encoding="utf-8")
    malformed = path.read_bytes()

    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        mcp_brain_state.read_state(path)

    assert path.read_bytes() == malformed
    path.write_bytes(b"x" * 1_000_000)
    oversized = path.read_bytes()

    with pytest.raises(RuntimeError, match="state exceeds its byte limit"):
        mcp_brain_state.read_state(path)

    assert path.read_bytes() == oversized


def test_read_state_rejects_legacy_and_copied_endpoint_manifests(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_state

    endpoint = "127.0.0.1:50151"
    path = mcp_brain_state.runtime_state_path(endpoint, runtime_dir=tmp_path)
    path.write_text(
        json.dumps(
            {
                "schema": 1,
                "endpoint": endpoint,
                "fingerprint": "sha256:current",
                "pid": 1234,
                "process_identity": "identity",
                "leases": {},
            }
        ),
        encoding="utf-8",
    )
    legacy = path.read_bytes()

    with pytest.raises(RuntimeError, match="runtime state is invalid"):
        mcp_brain_state.read_state(path)

    assert path.read_bytes() == legacy
    path.write_text(
        json.dumps(
            {
                "schema": 2,
                "endpoint": "127.0.0.1:50152",
                "fingerprint": "sha256:current",
                "capacity": {"global_limit": 12, "heavy_limit": 2, "long_poll_limit": 4},
                "operational_profile": {
                    "global_limit": 12,
                    "heavy_limit": 2,
                    "long_poll_limit": 4,
                    "code_map_refresh_quiet_delay_ms": 300,
                    "code_map_refresh_max_delay_ms": 2000,
                    "jobs_idle_poll_ms": 100,
                    "code_map_cache_reuse_enabled": False,
                },
                "pid": 1234,
                "process_identity": "identity",
                "leases": {},
                "lease_sequence": 0,
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="runtime endpoint is ambiguous"):
        mcp_brain_state.inspect_brain_runtime(endpoint, runtime_dir=tmp_path)


def test_write_state_rejects_non_runtime_manifest_basename(tmp_path: Path) -> None:
    from contextunity.cli.local import mcp_brain_state

    path = tmp_path / "attacker-selected.json"

    with pytest.raises(RuntimeError, match="runtime state filename is invalid"):
        mcp_brain_state.write_state(path, _runtime_state())

    assert not path.exists()


def test_write_state_syncs_staged_file_before_publish_then_runtime_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime_files, mcp_brain_state

    path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)
    events: list[str] = []
    original_fsync = mcp_brain_runtime_files.os.fsync
    original_replace = mcp_brain_runtime_files.RuntimeDirectory.replace_file

    def fsync(descriptor: int) -> None:
        mode = mcp_brain_runtime_files.os.fstat(descriptor).st_mode
        events.append("directory" if mcp_brain_runtime_files.stat.S_ISDIR(mode) else "staged")
        original_fsync(descriptor)

    def replace(
        directory: mcp_brain_runtime_files.RuntimeDirectory,
        staged_name: str,
        target_name: str,
    ) -> None:
        events.append("replace")
        original_replace(directory, staged_name, target_name)

    monkeypatch.setattr(mcp_brain_runtime_files.os, "fsync", fsync)
    monkeypatch.setattr(mcp_brain_runtime_files.RuntimeDirectory, "replace_file", replace)

    mcp_brain_state.write_state(path, _runtime_state())

    assert events == ["staged", "replace", "directory"]


def test_write_state_keeps_replaced_staging_name_when_publish_fails_identity_check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime_files, mcp_brain_state

    path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)

    def replace(
        directory: mcp_brain_runtime_files.RuntimeDirectory,
        staged_name: str,
        target_name: str,
    ) -> None:
        _ = (directory, target_name)
        attacker_file = tmp_path / staged_name
        attacker_file.unlink()
        attacker_file.write_bytes(b"attacker")
        raise OSError("injected publish failure")

    monkeypatch.setattr(mcp_brain_runtime_files.RuntimeDirectory, "replace_file", replace)

    with pytest.raises(OSError, match="injected publish failure"):
        mcp_brain_state.write_state(path, _runtime_state())

    staged = list(tmp_path.glob(".*.tmp"))
    assert len(staged) == 1
    assert staged[0].read_bytes() == b"attacker"


def test_write_state_reports_published_identity_when_directory_sync_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.cli.local import mcp_brain_runtime_files, mcp_brain_state

    path = mcp_brain_state.runtime_state_path("127.0.0.1:50151", runtime_dir=tmp_path)

    def fsync(_directory: mcp_brain_runtime_files.RuntimeDirectory) -> None:
        raise OSError("injected directory sync failure")

    monkeypatch.setattr(mcp_brain_runtime_files.RuntimeDirectory, "fsync", fsync)

    with pytest.raises(mcp_brain_state.PublishedStateSyncError) as raised:
        mcp_brain_state.write_state(path, _runtime_state())

    assert path.exists()
    assert raised.value.identity == (path.stat().st_dev, path.stat().st_ino)
