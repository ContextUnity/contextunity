"""Shared SQLite and process setup for Forge job owner tests."""

from __future__ import annotations

import sqlite3
import time
from collections.abc import Generator
from contextlib import contextmanager
from multiprocessing.process import BaseProcess
from pathlib import Path

import pytest

from contextunity.forge.jobs.contracts import CODE_MAP_REFRESH_KIND
from contextunity.forge.jobs.repository import ForgeJobRepository


def enqueue(repository: ForgeJobRepository, revision: str) -> str:
    """Enqueue the canonical code-map refresh test job."""
    return repository.enqueue(
        workspace_id="workspace-1",
        kind=CODE_MAP_REFRESH_KIND,
        resource_key="workspace-1",
        revision=revision,
        payload={},
    )["job_id"]


@contextmanager
def sqlite_connection(database: Path) -> Generator[sqlite3.Connection]:
    """Open a transaction that rolls back failed adversarial setup."""
    connection = sqlite3.connect(database)
    try:
        yield connection
    except BaseException:
        connection.rollback()
        raise
    else:
        connection.commit()
    finally:
        connection.close()


def assert_process_exit(
    process: BaseProcess, timeout: float = 10, expected_exitcode: int = 0
) -> None:
    """Require exit and cleanup within the caller's declared total deadline."""
    deadline = time.monotonic() + timeout
    escalation_seconds = min(timeout / 2, 0.05)
    terminate_deadline = deadline - escalation_seconds
    kill_deadline = deadline - escalation_seconds / 2

    def join_before_deadline(join_deadline: float = deadline) -> None:
        process.join(max(join_deadline - time.monotonic(), 0.0))

    def kill_and_reap_before_deadline() -> None:
        process.kill()
        join_before_deadline()
        if process.is_alive():
            pytest.fail("job process survived SIGKILL cleanup")

    try:
        join_before_deadline(terminate_deadline)
        if process.is_alive():
            process.terminate()
            join_before_deadline(kill_deadline)
            if process.is_alive():
                kill_and_reap_before_deadline()
            pytest.fail(f"job process did not exit within {timeout} seconds")
        assert process.exitcode == expected_exitcode
    finally:
        if process.is_alive():
            kill_and_reap_before_deadline()
        if not process.is_alive():
            process.close()
