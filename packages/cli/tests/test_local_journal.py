"""Bounded read-only journal presentation helpers."""

import asyncio
from collections.abc import Awaitable

import pytest
from contextunity.cli.local import journal
from contextunity.cli.local.journal import sanitize_journal_line


class _PendingJournalStdout:
    async def read(self, _limit: int) -> bytes:
        return await asyncio.Future[bytes]()


class _ReapableJournalProcess:
    def __init__(self) -> None:
        self.stdout = _PendingJournalStdout()
        self.returncode: int | None = None
        self.terminate_calls = 0
        self.kill_calls = 0
        self.wait_calls = 0

    async def wait(self) -> int:
        self.wait_calls += 1
        self.returncode = 0
        return 0

    def terminate(self) -> None:
        self.terminate_calls += 1

    def kill(self) -> None:
        self.kill_calls += 1


def test_journal_text_is_redacted_and_literal_before_retention() -> None:
    line = "[bold]Bearer very-secret-token password=also-secret[/bold]"

    sanitized = sanitize_journal_line(line)

    assert "very-secret-token" not in sanitized
    assert "also-secret" not in sanitized
    assert "[bold]" not in sanitized
    assert "[redacted]" in sanitized


def test_journal_json_secret_is_redacted_before_retention() -> None:
    sanitized = sanitize_journal_line('{"token":"json-secret","name":"safe"}')

    assert "json-secret" not in sanitized
    assert "[redacted]" in sanitized


def test_read_unit_journal_deadline_reaps_child_after_terminate_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = _ReapableJournalProcess()
    timeouts: list[float] = []

    async def create_process(*_args: object, **_kwargs: object) -> _ReapableJournalProcess:
        return process

    async def time_out(awaitable: Awaitable[object], *, timeout: float) -> object:
        task = asyncio.ensure_future(awaitable)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        timeouts.append(timeout)
        raise TimeoutError

    monkeypatch.setattr(journal.asyncio, "create_subprocess_exec", create_process)
    monkeypatch.setattr(journal.asyncio, "wait_for", time_out)

    assert asyncio.run(journal.read_unit_journal("contextunity-local@local.service")) is None
    assert process.terminate_calls == 1
    assert process.kill_calls == 1
    assert process.wait_calls == 1
    assert len(timeouts) == 2
    assert timeouts[0] > 0
    assert timeouts[-1] == 1.0
