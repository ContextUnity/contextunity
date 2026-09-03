"""Fail-closed filesystem-state regressions for Forge MCP admission."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.forge.mcp.capacity import (
    CapacitySettings,
    ForgeMcpAdmissionStateError,
    McpCapacityAdmission,
)


@pytest.mark.parametrize(
    "bad_state",
    [
        "runtime-symlink",
        "intermediate-symlink",
        "runtime-mode",
        "admission-mode",
        "slot-mode",
    ],
)
def test_admission_state_validation_fails_closed(tmp_path: Path, bad_state: str) -> None:
    target = tmp_path / "target"
    target.mkdir()
    runtime_dir = tmp_path / "runtime"
    if bad_state == "runtime-symlink":
        runtime_dir.symlink_to(target, target_is_directory=True)
    elif bad_state == "intermediate-symlink":
        intermediate = tmp_path / "intermediate"
        intermediate.symlink_to(target, target_is_directory=True)
        runtime_dir = intermediate / "runtime"
    else:
        runtime_dir.mkdir(mode=0o700)
        runtime_dir.chmod(0o755 if bad_state == "runtime-mode" else 0o700)
        if bad_state != "runtime-mode":
            admission_dir = runtime_dir / "mcp-admission"
            admission_dir.mkdir(mode=0o700)
            admission_dir.chmod(0o755 if bad_state == "admission-mode" else 0o700)
            if bad_state == "slot-mode":
                slot = admission_dir / "global-00.lock"
                slot.touch(mode=0o644)
                slot.chmod(0o644)
    admission = McpCapacityAdmission(
        CapacitySettings(runtime_dir, global_limit=1, heavy_limit=1, long_poll_limit=1)
    )
    with pytest.raises(ForgeMcpAdmissionStateError):
        admission.acquire("get_doc_job_status")
    if bad_state == "runtime-mode":
        assert runtime_dir.stat().st_mode & 0o777 == 0o755
    if bad_state != "slot-mode" and runtime_dir.exists() and not runtime_dir.is_symlink():
        assert not list(runtime_dir.rglob("*.lock"))
