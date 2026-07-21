"""FaultSpool operator CLI only invokes explicit authorized Router SDK actions."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from contextunity.cli.commands import fault_spool
from contextunity.core.sdk.clients.router.fault_spool_models import FaultSpoolTerminalPurgeResult
from typer.testing import CliRunner


def test_purge_terminal_cli_invokes_bounded_router_retention_action(
    monkeypatch,
) -> None:
    calls: list[str] = []

    class _Router:
        async def purge_fault_spool_terminal_records(self) -> FaultSpoolTerminalPurgeResult:
            calls.append("purge")
            return FaultSpoolTerminalPurgeResult(
                purge_id=UUID("00000000-0000-0000-0000-000000000001"),
                actor_id="operator:alice",
                purged_count=1,
                retention_seconds=604800,
                purged_at=datetime(2026, 7, 17, tzinfo=UTC),
            )

        async def close(self) -> None:
            calls.append("close")

    class _Client:
        def router(self) -> _Router:
            return _Router()

    monkeypatch.setattr(fault_spool, "_client", lambda *_args: _Client())

    result = CliRunner().invoke(fault_spool.fault_spool_app, ["purge-terminal", "--json"])

    assert result.exit_code == 0, result.output
    assert '"purged_count": 1' in result.output
    assert calls == ["purge", "close"]


def test_fault_spool_cli_exposes_only_explicit_operator_actions() -> None:
    result = CliRunner().invoke(fault_spool.fault_spool_app, ["--help"])

    assert result.exit_code == 0, result.output
    assert "purge-terminal" in result.output
    assert "replay" in result.output
    assert "discard" in result.output
