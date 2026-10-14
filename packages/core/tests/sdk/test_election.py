"""Process election lease contract tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.sdk.bootstrap.election import claim_executor_lease


@pytest.mark.unit
def test_claim_executor_lease_uses_configured_runtime_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "sdk-runtime"
    lease = None
    try:
        with monkeypatch.context() as scoped_env:
            scoped_env.setenv("CU_SDK_RUNTIME_DIR", str(runtime_dir))
            reset_core_config()

            lease = claim_executor_lease(project_id="project-a")

            assert lease is not None
            assert get_core_config().sdk_runtime_dir == runtime_dir
            assert runtime_dir.is_dir()
            assert tuple(runtime_dir.iterdir())
    finally:
        if lease is not None:
            lease.release()
        reset_core_config()


@pytest.mark.unit
def test_claim_executor_lease_fails_when_runtime_path_is_not_a_directory(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_path = tmp_path / "runtime-file"
    runtime_path.write_text("file", encoding="utf-8")
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(runtime_path))
    reset_core_config()
    try:
        with pytest.raises(FileExistsError):
            claim_executor_lease(project_id="project-a")
    finally:
        reset_core_config()


@pytest.mark.unit
def test_executor_lease_release_is_idempotent_and_allows_reacquisition(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    runtime_dir = tmp_path / "sdk-runtime"
    monkeypatch.setenv("CU_SDK_RUNTIME_DIR", str(runtime_dir))
    reset_core_config()
    first_lease = None
    second_lease = None
    try:
        first_lease = claim_executor_lease(project_id="project-a")
        assert first_lease is not None

        first_lease.release()
        first_lease.release()

        second_lease = claim_executor_lease(project_id="project-a")
        assert second_lease is not None
    finally:
        if second_lease is not None:
            second_lease.release()
        if first_lease is not None:
            first_lease.release()
        reset_core_config()
