"""Durable job and subscription admission for session checkpoints."""

from __future__ import annotations

from collections.abc import Callable

from contextunity.forge.jobs.contracts import TERMINAL_JOB_STATES, JobState
from contextunity.forge.jobs.repository import ForgeJobRepository
from contextunity.forge.jobs.runtime import open_job_repository

from .contracts import CheckpointJob
from .exceptions import LocalEvidenceInvariantError
from .identity import LocalWorkspace


def admit_checkpoint_job(
    workspace: LocalWorkspace,
    *,
    job_id: str,
    kind: str,
    consumer_key: str,
    sequence: int | None = None,
    revision: str | None = None,
    open_repository: Callable[[LocalWorkspace], ForgeJobRepository] | None = None,
) -> CheckpointJob:
    """Validate a queue receipt against its durable job and subscription records."""
    repository_factory = open_job_repository if open_repository is None else open_repository
    repository = repository_factory(workspace)

    def authoritative_status() -> tuple[JobState, int, str]:
        status = repository.status(workspace_id=workspace.workspace_id, job_id=job_id)
        state = status["state"]
        durable_sequence = status["sequence"]
        durable_revision = status["revision"]
        if (
            status["job_id"] != job_id
            or status["workspace_id"] != workspace.workspace_id
            or status["kind"] != kind
            or state not in {"queued", "running", *TERMINAL_JOB_STATES}
            or state == "superseded"
            or type(durable_sequence) is not int
            or durable_sequence < 1
            or type(durable_revision) is not str
            or not durable_revision
            or (sequence is not None and durable_sequence != sequence)
            or (revision is not None and durable_revision != revision)
        ):
            raise LocalEvidenceInvariantError(
                "checkpoint queue returned an inconsistent durable job"
            )
        return state, durable_sequence, durable_revision

    authoritative_status()
    subscription = repository.subscribe(
        workspace_id=workspace.workspace_id,
        job_id=job_id,
        consumer_key=consumer_key,
        ttl_seconds=300.0,
    )
    subscription_id = subscription["subscription_id"]
    if subscription["job_id"] != job_id or type(subscription_id) is not str or not subscription_id:
        raise LocalEvidenceInvariantError("checkpoint queue returned an inconsistent subscription")
    state, _, _ = authoritative_status()
    return CheckpointJob(
        job_id=job_id,
        kind=kind,
        state=state,
        subscription_id=subscription_id,
    )


__all__ = ["admit_checkpoint_job"]
