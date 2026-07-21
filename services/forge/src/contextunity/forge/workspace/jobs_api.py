"""Bounded public status and subscription operations for Forge workspace jobs."""

from __future__ import annotations

import asyncio

from contextunity.forge.jobs.runtime import open_job_repository

from .contracts import (
    WorkspaceJobEvent,
    WorkspaceJobEvents,
    WorkspaceJobStatus,
    WorkspaceJobSubscription,
)
from .exceptions import LocalEvidenceInvalidArgumentError
from .runtime import _workspace


def get_workspace_job_status(job_id: str) -> WorkspaceJobStatus:
    workspace = _workspace()
    status = open_job_repository(workspace).status(
        workspace_id=workspace.workspace_id,
        job_id=job_id,
    )
    return WorkspaceJobStatus(
        job_id=status["job_id"],
        workspace_id=status["workspace_id"],
        kind=status["kind"],
        state=status["state"],
        resource_key_hash=status["resource_key_hash"],
        revision=status["revision"],
        sequence=status["sequence"],
        attempt=status["attempt"],
        items_total=status["items_total"],
        items_completed=status["items_completed"],
        items_failed=status["items_failed"],
        result_code=status["result_code"],
        error_code=status["error_code"],
    )


def subscribe_workspace_job(
    job_id: str,
    consumer_key: str,
    ttl_seconds: int = 300,
) -> WorkspaceJobSubscription:
    workspace = _workspace()
    subscription = open_job_repository(workspace).subscribe(
        workspace_id=workspace.workspace_id,
        job_id=job_id,
        consumer_key=consumer_key,
        ttl_seconds=float(ttl_seconds),
    )
    return WorkspaceJobSubscription(**subscription)


async def read_workspace_job_events(
    subscription_id: str,
    limit: int = 20,
    wait_ms: int = 0,
) -> WorkspaceJobEvents:
    if wait_ms < 0 or wait_ms > 5_000:
        raise LocalEvidenceInvalidArgumentError("wait_ms must be between 0 and 5000")
    workspace = _workspace()
    repository = open_job_repository(workspace)
    deadline = asyncio.get_running_loop().time() + wait_ms / 1000
    events = repository.read_events(
        workspace_id=workspace.workspace_id,
        subscription_id=subscription_id,
        limit=limit,
    )
    while not events and asyncio.get_running_loop().time() < deadline:
        await asyncio.sleep(min(0.1, max(0.0, deadline - asyncio.get_running_loop().time())))
        events = repository.read_events(
            workspace_id=workspace.workspace_id,
            subscription_id=subscription_id,
            limit=limit,
        )
    typed = [WorkspaceJobEvent(**event) for event in events]
    next_cursor = (
        typed[-1].event_seq
        if typed
        else repository.subscription_cursor(
            workspace_id=workspace.workspace_id,
            subscription_id=subscription_id,
        )
    )
    return WorkspaceJobEvents(
        subscription_id=subscription_id,
        events=typed,
        next_cursor=next_cursor,
    )


def acknowledge_workspace_job_events(subscription_id: str, cursor: int) -> None:
    workspace = _workspace()
    open_job_repository(workspace).acknowledge(
        workspace_id=workspace.workspace_id,
        subscription_id=subscription_id,
        cursor=cursor,
    )
