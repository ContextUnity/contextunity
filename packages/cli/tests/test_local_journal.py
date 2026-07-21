"""Bounded read-only journal presentation helpers."""

import asyncio

from contextunity.cli.local import journal
from contextunity.cli.local.journal import sanitize_journal_line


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


def test_journal_total_deadline_covers_read_and_process_exit(monkeypatch) -> None:
    class _Stdout:
        async def read(self, _limit: int) -> bytes:
            await asyncio.sleep(1.05)
            return b"safe\n"

    class _Process:
        stdout = _Stdout()
        returncode: int | None = None

        def __init__(self) -> None:
            self.terminated = False

        async def wait(self) -> int:
            if not self.terminated:
                await asyncio.sleep(1.05)
            self.returncode = 0
            return 0

        def terminate(self) -> None:
            self.terminated = True
            self.returncode = 0

        def kill(self) -> None:
            self.terminate()

    process = _Process()

    async def _create_process(*_args: object, **_kwargs: object) -> _Process:
        return process

    monkeypatch.setattr(journal.asyncio, "create_subprocess_exec", _create_process)

    assert asyncio.run(journal.read_unit_journal("contextunity-local@local.service")) is None
    assert process.terminated
