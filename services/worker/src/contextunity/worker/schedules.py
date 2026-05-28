"""
Temporal Schedules utilities for contextunity.worker.
Provides helpers for creating and managing scheduled workflows.
Usage:
    python -m contextunity.worker.schedules list
    python -m contextunity.worker.schedules delete my-schedule-id
    from contextunity.worker.schedules import create_schedule, list_schedules
    await create_schedule(
        client=client,
        schedule_id="sync-daily",
        workflow=SyncWorkflow.run,
        args=["tenant-a"],
        task_queue="tenant-a-tasks",
        cron="0 6 * * *",
    )
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, List, Optional

from contextunity.core import get_contextunit_logger
from temporalio.client import (
    Client,
    Schedule,
    ScheduleActionStartWorkflow,
    ScheduleSpec,
)

logger = get_contextunit_logger(__name__)


@dataclass
class ScheduleConfig:
    """Configuration for a scheduled Temporal workflow."""

    schedule_id: str
    workflow_name: str
    workflow_class: Any  # Workflow type (or None for late binding)
    task_queue: str
    cron: str
    args: Optional[List[Any]] = None
    description: str = ""


# Worker stays agnostic: projects register schedules explicitly via manifests/RPC.
DEFAULT_SCHEDULES: List[ScheduleConfig] = []


async def get_temporal_client(host: str | None = None) -> Client:
    """Get Temporal client (host from config if not provided).

    Args:
        host (str): The host address of the service.

    Returns:
        Client: An instance of Client.
    """
    if host is None:
        from contextunity.worker.config import get_config

        host = get_config().temporal_host
    return await Client.connect(host)


async def create_schedule(
    client: Client,
    schedule_id: str,
    workflow: Callable[..., Any],
    task_queue: str,
    cron: str,
    args: Optional[List[Any]] = None,
    workflow_id: Optional[str] = None,
) -> str:
    """Create a Temporal schedule for a workflow.

    Args:
        client (Client): The client instance used for communication.
        schedule_id (str): The schedule id parameter.
        workflow (Callable): The workflow parameter.
        task_queue (str): The task queue parameter.
        cron (str): The cron parameter.
        args (Optional[List[Any]]): Positional arguments.
        workflow_id (Optional[str]): The workflow id parameter.

    Returns:
        str: The resulting string value.
    """
    wf_id = workflow_id or f"{schedule_id}-scheduled"

    try:
        await client.create_schedule(
            schedule_id,
            Schedule(
                action=ScheduleActionStartWorkflow(
                    workflow,
                    args=args or [],
                    id=wf_id,
                    task_queue=task_queue,
                ),
                spec=ScheduleSpec(
                    cron_expressions=[cron],
                ),
            ),
        )
        logger.info(f"Created schedule: {schedule_id}")
        return schedule_id
    except Exception as e:
        if "already exists" in str(e).lower():
            logger.warning(f"Schedule {schedule_id} already exists")
            return schedule_id
        raise


async def list_schedules(
    client: Client | None = None,
    temporal_host: str | None = None,
) -> list[dict[str, Any]]:
    """List all schedules.

    Args:
        client (Client): The client instance used for communication.
        temporal_host (str): The temporal host parameter.

    Returns:
        List[dict]: A list of List[dict].
    """
    if client is None:
        client = await get_temporal_client(temporal_host)

    schedules = []
    async for schedule in await client.list_schedules():
        info = schedule.info
        action = getattr(info, "action", None) if info else None
        workflow_name = getattr(action, "workflow", None) if action else None
        schedules.append(
            {
                "id": schedule.id,
                "workflow": workflow_name,
            }
        )

    return schedules


async def delete_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Delete a schedule by ID.

    Args:
        schedule_id (str): The schedule id parameter.
        client (Client): The client instance used for communication.
        temporal_host (str): The temporal host parameter.

    Returns:
        bool: True if the operation was successful, False otherwise.
    """
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.delete()
        logger.info(f"Deleted schedule: {schedule_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to delete schedule {schedule_id}: {e}")
        return False


async def pause_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Pause a schedule.

    Args:
        schedule_id (str): The schedule id parameter.
        client (Client): The client instance used for communication.
        temporal_host (str): The temporal host parameter.

    Returns:
        bool: True if the operation was successful, False otherwise.
    """
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.pause()
        logger.info(f"Paused schedule: {schedule_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to pause schedule {schedule_id}: {e}")
        return False


async def unpause_schedule(
    schedule_id: str,
    client: Client | None = None,
    temporal_host: str | None = None,
) -> bool:
    """Unpause a schedule.

    Args:
        schedule_id (str): The schedule id parameter.
        client (Client): The client instance used for communication.
        temporal_host (str): The temporal host parameter.

    Returns:
        bool: True if the operation was successful, False otherwise.
    """
    if client is None:
        client = await get_temporal_client(temporal_host)

    try:
        handle = client.get_schedule_handle(schedule_id)
        await handle.unpause()
        logger.info(f"Unpaused schedule: {schedule_id}")
        return True
    except Exception as e:
        logger.error(f"Failed to unpause schedule {schedule_id}: {e}")
        return False


# CLI
async def _cli_main():
    """CLI entry point."""
    import argparse

    parser = argparse.ArgumentParser(description="Manage Temporal schedules")
    subparsers = parser.add_subparsers(dest="command", required=True)

    # list
    subparsers.add_parser("list", help="List all schedules")

    # delete
    delete_parser = subparsers.add_parser("delete", help="Delete a schedule")
    delete_parser.add_argument("schedule_id", help="Schedule ID to delete")

    # pause
    pause_parser = subparsers.add_parser("pause", help="Pause a schedule")
    pause_parser.add_argument("schedule_id", help="Schedule ID to pause")

    # unpause
    unpause_parser = subparsers.add_parser("unpause", help="Unpause a schedule")
    unpause_parser.add_argument("schedule_id", help="Schedule ID to unpause")

    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO)

    if args.command == "list":
        schedules = await list_schedules()
        if schedules:
            for s in schedules:
                print(f"  {s['id']}: {s['workflow']}")
        else:
            print("No schedules found")

    elif args.command == "delete":
        await delete_schedule(args.schedule_id)

    elif args.command == "pause":
        await pause_schedule(args.schedule_id)

    elif args.command == "unpause":
        await unpause_schedule(args.schedule_id)


def main():
    """Run the CLI schedule command runner."""
    import asyncio

    asyncio.run(_cli_main())


if __name__ == "__main__":
    main()

__all__ = [
    "ScheduleConfig",
    "DEFAULT_SCHEDULES",
    "get_temporal_client",
    "create_schedule",
    "list_schedules",
    "delete_schedule",
    "pause_schedule",
    "unpause_schedule",
]
