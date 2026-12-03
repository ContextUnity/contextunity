"""
Temporal Schedules utilities for contextunity.worker.
Provides helpers for creating and managing scheduled workflows.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from enum import StrEnum
from itertools import pairwise
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from contextunity.core import get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, JsonValue, is_json_value
from contextunity.worker.core.exceptions import WorkerScheduleBusyError, WorkerValidationError
from huey.api import crontab
from temporalio.api.workflowservice.v1 import DeleteScheduleRequest
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleAlreadyRunningError,
    ScheduleOverlapPolicy,
    SchedulePolicy,
    ScheduleSpec,
    ScheduleState,
    ScheduleUpdate,
)
from temporalio.service import RPCError, RPCStatusCode

logger = get_contextunit_logger(__name__)

CRON_FLOOR_MINUTES = 5
"""Minimum gap, in minutes, between two firings of a tenant schedule."""
_CRON_DAY_START = datetime(2000, 1, 1)
_CRON_HORIZON_DAYS = 28 * 366
_CronMatcher = Callable[[datetime], bool]


class ScheduleOverlap(StrEnum):
    """Closed overlap policy for a schedule whose previous run is still active."""

    SKIP = "skip"
    BUFFER_ONE = "buffer_one"


class ScheduleRegistrationMode(StrEnum):
    """``upsert`` only writes the batch; ``replace`` also deletes project schedules absent from it."""

    UPSERT = "upsert"
    REPLACE = "replace"


_OVERLAP_POLICIES = {
    ScheduleOverlap.SKIP: ScheduleOverlapPolicy.SKIP,
    ScheduleOverlap.BUFFER_ONE: ScheduleOverlapPolicy.BUFFER_ONE,
}


@dataclass(frozen=True, slots=True)
class ScheduleConfig:
    """Configuration for a scheduled Temporal workflow."""

    schedule_id: str
    workflow_name: str
    cron: str
    task_queue: str | None = None
    timezone: str | None = None
    overlap: ScheduleOverlap = ScheduleOverlap.SKIP
    args: list[JsonValue] | None = None
    description: str = ""


DEFAULT_SCHEDULES: list[ScheduleConfig] = []
_REGISTRATION_LOCK_PREFIX = "__contextunity_worker_schedule_registration_lock__:"


def registration_lock_id(tenant_id: str, project_id: str) -> str:
    """Derive one collision-resistant Temporal lock ID for an exact tenant/project pair."""
    identity = json.dumps([tenant_id, project_id], ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    return f"{_REGISTRATION_LOCK_PREFIX}{digest}"


def is_registration_lock_id(schedule_id: str) -> bool:
    """Keep caller-owned schedule IDs outside the reserved lock namespace."""
    return schedule_id.startswith(_REGISTRATION_LOCK_PREFIX)


async def acquire_registration_lock(client: Client, tenant_id: str, project_id: str) -> str:
    """Create a paused, durable mutex before touching project schedules."""
    lock_id = registration_lock_id(tenant_id, project_id)
    lock = Schedule(
        action=ScheduleActionStartWorkflow(
            "ContextUnityScheduleRegistrationLock",
            id=f"{lock_id}-unused",
            task_queue="contextunity-schedule-registration-lock",
        ),
        spec=ScheduleSpec(cron_expressions=["0 0 1 1 *"]),
        state=ScheduleState(paused=True, note="Worker schedule registration lock; remove only after recovery"),
    )
    try:
        _ = await client.create_schedule(lock_id, lock)
    except ScheduleAlreadyRunningError as exc:
        raise WorkerScheduleBusyError("Schedule registration is already in progress") from exc
    except Exception as exc:
        raise WorkerScheduleBusyError("Schedule registration lock state is uncertain") from exc
    return lock_id


async def delete_schedule_once(client: Client, schedule_id: str) -> None:
    """Delete once without SDK retries or a read-then-delete race."""
    request = DeleteScheduleRequest(namespace=client.namespace, schedule_id=schedule_id, identity=client.identity)
    _ = await client.workflow_service.delete_schedule(request, retry=False)


async def release_registration_lock_once(client: Client, lock_id: str) -> None:
    """Send one non-retried delete; an ambiguous result must never be retried."""
    try:
        await delete_schedule_once(client, lock_id)
    except Exception as exc:
        raise WorkerScheduleBusyError("Schedule registration lock release is uncertain") from exc


def _validate_cron(cron: str, zone: ZoneInfo) -> None:
    """Reject a cron that huey cannot parse strictly or whose real firings in ``zone`` come closer than the floor.

    Wall-clock gaps within one day are checked once. Each date in a 28-year horizon
    from today (the full Gregorian date/weekday cycle) is then tested for eligibility
    with standard cron day semantics (day-of-month OR day-of-week when both are
    restricted). An eligible date's first firing is compared with the previous
    date's last firing as UTC instants, and a date whose UTC offset changes (DST)
    compares every firing as UTC instants: an ambiguous wall time fires in both
    occurrences and a wall time skipped by DST never occurs.
    """
    fields = cron.split()
    if len(fields) != 5:
        raise ValueError("cron must have exactly five fields")
    minute, hour, day, month, day_of_week = fields
    fires = cast(_CronMatcher, crontab(minute, hour, strict=True))
    by_date = cast(_CronMatcher, crontab("*", "*", day, month, "*", strict=True))
    by_weekday = cast(_CronMatcher, crontab("*", "*", "*", month, day_of_week, strict=True))
    either_day = day != "*" and day_of_week != "*"
    floor = timedelta(minutes=CRON_FLOOR_MINUTES)
    floor_error = ValueError(f"cron fires more often than every {CRON_FLOOR_MINUTES} minutes")
    times = [timedelta(minutes=m) for m in range(24 * 60) if fires(_CRON_DAY_START + timedelta(minutes=m))]
    if any(later - earlier < floor for earlier, later in pairwise(times)):
        raise floor_error
    start = datetime.combine(datetime.now(UTC).date(), time())
    previous_last: datetime | None = None
    for offset in range(_CRON_HORIZON_DAYS):
        midnight = start + timedelta(days=offset)
        matches = (by_date(midnight), by_weekday(midnight))
        if not (any(matches) if either_day else all(matches)):
            previous_last = None
            continue
        bounds = (midnight, midnight + timedelta(days=1))
        shifts = len({bound.replace(tzinfo=zone, fold=fold).utcoffset() for bound in bounds for fold in (0, 1)}) > 1
        walls = [midnight + moment for moment in (times if shifts else dict.fromkeys((times[0], times[-1])))]
        firings: set[datetime] = set() if previous_last is None else {previous_last}
        for wall in walls:
            for fold in (0, 1):
                instant = wall.replace(tzinfo=zone, fold=fold).astimezone(UTC)
                if instant.astimezone(zone).replace(tzinfo=None) == wall:
                    firings.add(instant)
        instants = sorted(firings)
        if any(later - earlier < floor for earlier, later in pairwise(instants)):
            raise floor_error
        previous_last = instants[-1] if instants else None


async def delete_absent_schedules(client: Client, prefix: str, keep_ids: set[str]) -> list[str]:
    """Delete, in one list pass, every schedule under ``prefix`` that is not in ``keep_ids``.

    Lock IDs are never targeted. A schedule already gone (``NOT_FOUND``) counts as
    deleted; any other delete failure propagates. Returns the deleted IDs.
    """
    stale_ids = [
        schedule.id
        async for schedule in await client.list_schedules()
        if schedule.id.startswith(prefix) and schedule.id not in keep_ids and not is_registration_lock_id(schedule.id)
    ]
    for schedule_id in stale_ids:
        try:
            await delete_schedule_once(client, schedule_id)
        except RPCError as exc:
            if exc.status != RPCStatusCode.NOT_FOUND:
                raise
        logger.info("Deleted schedule absent from replace batch: %s", schedule_id)
    return stale_ids


def schedule_config_from_wire(data: ContextUnitPayload) -> ScheduleConfig:
    """Build ``ScheduleConfig`` from a manifest/RPC schedule dictionary.

    Raises ``ValueError`` for a missing required key, an unparseable or sub-floor
    cron, an unknown overlap policy, an unknown time zone, or non-JSON args.
    """
    schedule_id = data.get("schedule_id")
    if not isinstance(schedule_id, str) or not schedule_id:
        raise ValueError("schedule_id is required")

    workflow_name = data.get("workflow_name")
    if not isinstance(workflow_name, str) or not workflow_name:
        raise ValueError("workflow_name is required")

    task_queue = data.get("task_queue")
    if task_queue is not None and (not isinstance(task_queue, str) or not task_queue):
        raise ValueError("task_queue must be a nonempty string")

    timezone = data.get("timezone")
    if timezone is not None:
        if not isinstance(timezone, str) or not timezone:
            raise ValueError("timezone must be a nonempty string")
        try:
            zone = ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("timezone is not a known IANA time zone") from exc
    else:
        zone = ZoneInfo("UTC")

    cron = data.get("cron")
    if not isinstance(cron, str) or not cron:
        raise ValueError("cron is required")
    _validate_cron(cron, zone)

    overlap_raw = data.get("overlap", ScheduleOverlap.SKIP.value)
    if not isinstance(overlap_raw, str):
        raise ValueError("overlap must be a string")
    overlap = ScheduleOverlap(overlap_raw)

    args_raw = data.get("args")
    args: list[JsonValue] | None = None
    if args_raw is not None:
        if not is_json_value(args_raw) or not isinstance(args_raw, list):
            raise ValueError("args must be a JSON-compatible array")
        args = args_raw

    description_raw = data.get("description")
    description = description_raw if isinstance(description_raw, str) else ""

    return ScheduleConfig(
        schedule_id=schedule_id,
        workflow_name=workflow_name,
        cron=cron,
        task_queue=task_queue,
        timezone=timezone,
        overlap=overlap,
        args=args,
        description=description,
    )


async def get_temporal_client(host: str | None = None) -> Client:
    """Get Temporal client (host from config if not provided)."""
    if host is None:
        from contextunity.worker.config import get_config

        host = get_config().temporal_host
    from contextunity.worker.core.temporal_client import connect_temporal_client

    return await connect_temporal_client(host)


async def create_schedule(
    client: Client,
    schedule_id: str,
    workflow: str,
    task_queue: str,
    cron: str,
    args: list[JsonValue] | None = None,
    workflow_id: str | None = None,
    overlap: ScheduleOverlap = ScheduleOverlap.SKIP,
    timezone: str | None = None,
    created_schedule_ids: list[str] | None = None,
) -> str:
    """Create or reconcile a Temporal schedule for a workflow.

    When supplied, ``created_schedule_ids`` receives only IDs created by this
    call, never IDs reconciled from an existing Temporal schedule.
    """
    wf_id = workflow_id or f"{schedule_id}-scheduled"

    schedule = Schedule(
        action=ScheduleActionStartWorkflow(
            workflow,
            args=args or [],
            id=wf_id,
            task_queue=task_queue,
        ),
        spec=ScheduleSpec(cron_expressions=[cron], time_zone_name=timezone),
        policy=SchedulePolicy(overlap=_OVERLAP_POLICIES[overlap]),
    )
    try:
        _ = await client.create_schedule(
            schedule_id,
            schedule,
        )
        if created_schedule_ids is not None:
            created_schedule_ids.append(schedule_id)
        logger.info("Created schedule: %s", schedule_id)
        return schedule_id
    except ScheduleAlreadyRunningError:
        handle = client.get_schedule_handle(schedule_id)
        await handle.update(lambda _input: ScheduleUpdate(schedule=schedule))
        logger.info("Reconciled schedule: %s", schedule_id)
        return schedule_id
    except RPCError as exc:
        if exc.status == RPCStatusCode.INVALID_ARGUMENT:
            raise WorkerValidationError("Temporal rejected schedule configuration") from exc
        raise


async def list_schedules(
    client: Client | None = None,
    temporal_host: str | None = None,
) -> list[dict[str, str | None]]:
    """List all schedules."""
    if client is None:
        client = await get_temporal_client(temporal_host)

    schedules: list[dict[str, str | None]] = []
    async for schedule in await client.list_schedules():
        schedules.append(
            {
                "id": schedule.id,
                "workflow": None,
            }
        )

    return schedules


async def delete_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Delete a schedule by ID."""
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.delete()
        logger.info("Deleted schedule: %s", schedule_id)
        return True
    except Exception as exc:
        logger.error("Failed to delete schedule %s: %s", schedule_id, exc)
        return False


async def pause_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Pause a schedule."""
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.pause()
        logger.info("Paused schedule: %s", schedule_id)
        return True
    except Exception as exc:
        logger.error("Failed to pause schedule %s: %s", schedule_id, exc)
        return False


async def unpause_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Unpause a schedule."""
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.unpause()
        logger.info("Unpaused schedule: %s", schedule_id)
        return True
    except Exception as exc:
        logger.error("Failed to unpause schedule %s: %s", schedule_id, exc)
        return False


def _schedule_command(namespace: argparse.Namespace) -> str:
    """Return the schedule CLI subcommand name."""
    raw = dict(vars(namespace))
    command = raw.get("command")
    if not isinstance(command, str) or not command:
        raise SystemExit("command is required")
    return command


def _schedule_id(namespace: argparse.Namespace) -> str:
    """Return the schedule id positional argument."""
    raw = dict(vars(namespace))
    schedule_id = raw.get("schedule_id")
    if not isinstance(schedule_id, str) or not schedule_id:
        raise SystemExit("schedule_id is required")
    return schedule_id


async def _cli_main() -> None:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Manage Temporal schedules")
    subparsers = parser.add_subparsers(dest="command", required=True)

    _ = subparsers.add_parser("list", help="List all schedules")

    delete_parser = subparsers.add_parser("delete", help="Delete a schedule")
    _ = delete_parser.add_argument("schedule_id", help="Schedule ID to delete")

    pause_parser = subparsers.add_parser("pause", help="Pause a schedule")
    _ = pause_parser.add_argument("schedule_id", help="Schedule ID to pause")

    unpause_parser = subparsers.add_parser("unpause", help="Unpause a schedule")
    _ = unpause_parser.add_argument("schedule_id", help="Schedule ID to unpause")

    namespace = parser.parse_args()
    command = _schedule_command(namespace)

    logging.basicConfig(level=logging.INFO)

    match command:
        case "list":
            schedules = await list_schedules()
            if schedules:
                for entry in schedules:
                    print(f"  {entry['id']}: {entry['workflow']}")
            else:
                print("No schedules found")
        case "delete":
            _ = await delete_schedule(_schedule_id(namespace))
        case "pause":
            _ = await pause_schedule(_schedule_id(namespace))
        case "unpause":
            _ = await unpause_schedule(_schedule_id(namespace))
        case _:
            raise SystemExit(f"Unknown command: {command!r}")


def main() -> None:
    """Run the CLI schedule command runner."""
    import asyncio

    asyncio.run(_cli_main())


if __name__ == "__main__":
    main()

__all__ = [
    "CRON_FLOOR_MINUTES",
    "ScheduleConfig",
    "ScheduleOverlap",
    "ScheduleRegistrationMode",
    "DEFAULT_SCHEDULES",
    "get_temporal_client",
    "create_schedule",
    "list_schedules",
    "delete_schedule",
    "pause_schedule",
    "unpause_schedule",
    "schedule_config_from_wire",
    "registration_lock_id",
    "is_registration_lock_id",
    "acquire_registration_lock",
    "delete_schedule_once",
    "delete_absent_schedules",
    "release_registration_lock_once",
]
