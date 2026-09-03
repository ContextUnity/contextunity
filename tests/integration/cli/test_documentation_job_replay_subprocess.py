"""Real-worker documentation lifecycle proof through the Brain gRPC seam."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

import pytest
from contextunity.forge.config import reset_config
from contextunity.forge.jobs.contracts import JobStatus
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.lab.mcp.tools.doc_job_tools import (
    get_doc_job_status as get_public_doc_job_status,
)

from services.forge.tests.support.worker_authority_harness import (
    mcp_owned_worker,
    read_embedding_observation,
)

pytestmark = [pytest.mark.integration, pytest.mark.forge_mcp]

TerminalState = Literal["succeeded", "failed"]


def _wait_for_terminal_status(
    repository: ForgeJobRepository,
    *,
    workspace_id: str,
    job_id: str,
) -> JobStatus:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        status = repository.status(workspace_id=workspace_id, job_id=job_id)
        if status["state"] in {"succeeded", "failed"}:
            return status
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.05, remaining))
    raise TimeoutError("worker did not reach a terminal documentation state")


def _wait_for_ingress(
    path: Path,
    process_id: int,
) -> None:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if path.exists():
            return
        if not Path(f"/proc/{process_id}").exists():
            raise RuntimeError("worker exited before the controlled Brain ingress")
        remaining = deadline - time.monotonic()
        if remaining > 0:
            time.sleep(min(0.05, remaining))
    raise TimeoutError("worker did not reach the controlled Brain ingress")


@pytest.mark.parametrize(
    ("terminal_state", "terminal_failure"),
    [("succeeded", False), ("failed", True)],
)
def test_queued_documentation_job_reaches_terminal_state_through_real_worker_and_brain_grpc(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    terminal_state: TerminalState,
    terminal_failure: bool,
) -> None:
    """A public queued job is claimed, bounded, and sanitized after real gRPC work."""
    cache_root = tmp_path / "cache"
    runtime_dir = tmp_path / "runtime"
    workspace_root = Path.cwd()
    monkeypatch.setenv("FORGE_WORKSPACE_ROOT", str(workspace_root))
    monkeypatch.setenv("FORGE_WORKSPACE_CACHE_ROOT", str(cache_root))
    reset_config()

    with mcp_owned_worker(
        cache_root,
        runtime_dir,
        controlled_document_ingest=True,
        terminal_document_ingest_failure=terminal_failure,
        defer_start=True,
    ) as (workspace, process, _worker_contract, job_id, ingress, observation_path):
        repository = ForgeJobRepository(workspace.cache_dir / "forge-jobs.sqlite3")
        queued = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
        assert queued["state"] == "queued"
        assert (queued["items_total"], queued["items_completed"], queued["items_failed"]) == (
            0,
            0,
            0,
        )

        (runtime_dir / "start").write_text("start", encoding="utf-8")
        _wait_for_ingress(ingress, process.pid)
        assert process.poll() is None
        running = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
        assert running["state"] == "running"
        assert (running["items_total"], running["items_completed"], running["items_failed"]) == (
            1,
            0,
            0,
        )

        (runtime_dir / "document-ingest-release").touch()
        terminal = _wait_for_terminal_status(
            repository,
            workspace_id=workspace.workspace_id,
            job_id=job_id,
        )
        expected_progress = (1, 0) if terminal_state == "succeeded" else (0, 1)
        assert terminal["state"] == terminal_state
        assert (terminal["items_total"], terminal["items_completed"], terminal["items_failed"]) == (
            1,
            *expected_progress,
        )
        assert terminal["items_completed"] + terminal["items_failed"] <= terminal["items_total"]

        status = get_public_doc_job_status(job_id)
        observation = read_embedding_observation(observation_path)
        expected_failure = (
            (
                "FORGE_DOC_JOB_FAILED",
                "Documentation job failed; inspect local worker logs",
                "documentation_item_failed",
            )
            if terminal_failure
            else (None, None, None)
        )
        assert (
            status.job_id,
            status.status,
            status.files_total,
            status.files_completed,
            status.files_failed,
            status.error_code,
            status.error,
            status.failure_reason,
            status.successor_job_id,
            status.successor_state,
        ) == (
            job_id,
            terminal_state,
            1,
            expected_progress[0],
            expected_progress[1],
            *expected_failure,
            None,
            None,
        )
        assert observation["authorization_scheme"] == "Bearer"
        assert observation["tenant_id"] == "_doc"
        record_count = observation["record_count"]
        assert isinstance(record_count, int) and record_count > 0
        assert "controlled terminal failure" not in str(status)
