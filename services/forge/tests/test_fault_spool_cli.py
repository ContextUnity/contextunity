"""Forge's FaultSpool CLI remains explicitly read-only."""

from __future__ import annotations

from uuid import UUID

from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorRecord,
    FaultSpoolOperatorStatus,
    FaultSpoolStatus,
)
from typer.testing import CliRunner

from contextunity.forge import __main__ as forge_main
from contextunity.forge.cli.app import app


class _ReadOnlyClient:
    async def __aenter__(self) -> "_ReadOnlyClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None

    async def list_records(self, *, limit: int) -> list[FaultSpoolOperatorRecord]:
        assert limit == 20
        return [
            FaultSpoolOperatorRecord(
                record_id=UUID("00000000-0000-0000-0000-000000000001"),
                delivery_kind="occurrence",
                state="pending",
                attempt_count=1,
                next_attempt_at="2026-07-17T00:00:00Z",
                last_error_code="udb.delivery_failed",
            )
        ]

    async def get_status(self) -> FaultSpoolOperatorStatus:
        return FaultSpoolOperatorStatus(
            enabled=True,
            status=FaultSpoolStatus(
                pending_count=1,
                replayed_count=0,
                poison_count=0,
                discarded_by_policy_count=0,
                oldest_pending_age_seconds=1,
                capacity_state="available",
                last_error_code="udb.delivery_failed",
            ),
        )


def test_forge_entrypoint_routes_fault_spool_commands_to_the_cli(monkeypatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(forge_main.sys, "argv", ["contextunity-forge", "fault-spool-status"])
    monkeypatch.setattr(forge_main, "_run_cli", lambda: calls.append("cli"))

    forge_main.main()

    assert calls == ["cli"]


def test_forge_fault_spool_status_is_read_only(monkeypatch) -> None:
    monkeypatch.setattr(
        "contextunity.forge.data.router_fault_spool_client.RouterFaultSpoolClient",
        _ReadOnlyClient,
    )

    result = CliRunner().invoke(app, ["fault-spool-status", "--json"])

    assert result.exit_code == 0, result.stdout
    assert '"pending_count": 1' in result.stdout
    assert "ReplayFaultSpool" not in result.stdout
    assert "tenant_id" not in result.stdout


def test_forge_fault_spool_records_expose_only_sanitized_projection(monkeypatch) -> None:
    monkeypatch.setattr(
        "contextunity.forge.data.router_fault_spool_client.RouterFaultSpoolClient",
        _ReadOnlyClient,
    )

    result = CliRunner().invoke(app, ["fault-spool-records", "--json"])

    assert result.exit_code == 0, result.stdout
    assert '"delivery_kind": "occurrence"' in result.stdout
    assert "tenant_id" not in result.stdout
    assert "fault-spool-replay" not in CliRunner().invoke(app, ["--help"]).stdout
