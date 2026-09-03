"""Public Forge documentation CLI and worker contracts."""

from __future__ import annotations

import json
import multiprocessing
from multiprocessing.synchronize import Event
from pathlib import Path

import pytest
from contextunity.core.narrowing import as_int, as_json_dict, as_str
from support.documentation_jobs import documentation_workspace
from typer.testing import CliRunner

from contextunity.forge.cli.app import app
from contextunity.forge.documentation import jobs as documentation_jobs
from contextunity.forge.jobs.worker_lock import ForgeWorkerLock
from contextunity.forge.lab.core.exceptions import ForgeLabInvalidArgumentError

_PROCESS_DEADLINE_SECONDS = 2.0
_LOCK_TIMEOUT_SECONDS = 0.05


def _hold_worker_lock(path: str, ready: Event, release: Event) -> None:
    with ForgeWorkerLock(
        Path(path),
        timeout_seconds=_PROCESS_DEADLINE_SECONDS,
        owner_contract="active-process",
    ):
        ready.set()
        assert release.wait(_PROCESS_DEADLINE_SECONDS)


def test_docs_cli_enqueues_delete_and_reads_queued_status(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    workspace = documentation_workspace(tmp_path)
    monkeypatch.setattr(documentation_jobs, "resolve_job_workspace", lambda: workspace)

    runner = CliRunner()
    enqueued = runner.invoke(app, ["docs", "delete", "--source-path", "docs/old.md"])

    assert enqueued.exit_code == 0
    queued = as_json_dict(json.loads(enqueued.stdout))
    status = runner.invoke(app, ["docs", "status", as_str(queued["job_id"])])

    assert status.exit_code == 0
    readback = as_json_dict(json.loads(status.stdout))
    assert readback["job_id"] == queued["job_id"]
    assert as_str(readback["status"]) == "queued"
    assert as_int(readback["files_total"]) == 0


@pytest.mark.parametrize("job_id", ["not-a-uuid", "x" * 4096])
def test_status_rejects_malformed_or_oversized_id_before_database_access(job_id: str) -> None:
    result = CliRunner().invoke(app, ["docs", "status", job_id])

    assert isinstance(result.exception, ForgeLabInvalidArgumentError)


def test_once_worker_lock_wait_is_bounded(tmp_path: Path) -> None:
    path = tmp_path / "worker.lock"
    context = multiprocessing.get_context("spawn")
    ready = context.Event()
    release = context.Event()
    holder = context.Process(
        target=_hold_worker_lock,
        args=(str(path), ready, release),
    )
    holder.start()
    try:
        assert ready.wait(_PROCESS_DEADLINE_SECONDS)
        with pytest.raises(TimeoutError, match="Timed out"):
            ForgeWorkerLock(path, timeout_seconds=_LOCK_TIMEOUT_SECONDS).acquire()
    finally:
        release.set()
        holder.join(_PROCESS_DEADLINE_SECONDS)
        if holder.is_alive():
            holder.terminate()
            holder.join(_LOCK_TIMEOUT_SECONDS)
        if holder.is_alive():
            holder.kill()
        holder.join(_LOCK_TIMEOUT_SECONDS)
    assert holder.exitcode == 0
    with ForgeWorkerLock(path, timeout_seconds=_LOCK_TIMEOUT_SECONDS):
        pass


@pytest.mark.asyncio
@pytest.mark.parametrize("poll_seconds", [0.0, 60.1, float("inf"), float("nan")])
async def test_generic_worker_rejects_unbounded_poll_intervals(poll_seconds: float) -> None:
    from contextunity.forge.jobs.worker import run_worker

    with pytest.raises(ValueError, match="poll_seconds"):
        await run_worker(once=True, poll_seconds=poll_seconds)
