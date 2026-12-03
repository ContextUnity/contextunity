"""FaultSpool operator CLI only invokes explicit authorized Router SDK actions."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from contextunity.cli.client import CLIClient
from contextunity.cli.main import app
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk import RouterClient
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolAcknowledgement,
    FaultSpoolOperatorRecord,
    FaultSpoolOperatorStatus,
    FaultSpoolPolicyDisposition,
    FaultSpoolStatus,
)
from typer.testing import CliRunner


class FaultSpoolRouterFake(RouterClient):
    def __init__(
        self,
        calls: list[str],
        *,
        records: list[FaultSpoolOperatorRecord] | None = None,
        status: FaultSpoolOperatorStatus | None = None,
        list_error: RuntimeError | None = None,
    ) -> None:
        self.calls = calls
        self.records = records or []
        self.status = status
        self.list_error = list_error

    async def list_fault_spool_records(self, *, limit: int = 20) -> list[FaultSpoolOperatorRecord]:
        self.calls.append(f"list:{limit}")
        if self.list_error is not None:
            raise self.list_error
        return self.records

    async def get_fault_spool_status(self) -> FaultSpoolOperatorStatus:
        self.calls.append("status")
        assert self.status is not None
        return self.status

    async def close(self) -> None:
        self.calls.append("close")


def set_router_for_cli(monkeypatch: pytest.MonkeyPatch, router: RouterClient) -> None:
    def router_for_cli(_client: CLIClient) -> RouterClient:
        return router

    monkeypatch.setattr(CLIClient, "router", router_for_cli)


def test_fault_spool_cli_rejects_missing_bearer_and_config(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CU_OPERATOR_CREDENTIALS", "/nonexistent/credentials.json")

    result = CliRunner().invoke(app, ["fault-spool", "status", "--json"])

    assert result.exit_code == 1
    assert isinstance(result.exception, ConfigurationError)
    assert "Unknown operator profile 'local'" in str(result.exception)


def test_fault_spool_records_cli_emits_complete_allowed_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    router = FaultSpoolRouterFake(
        calls,
        records=[
            FaultSpoolOperatorRecord(
                record_id=UUID("00000000-0000-0000-0000-000000000002"),
                delivery_kind="occurrence",
                state="discarded_by_policy",
                attempt_count=3,
                next_attempt_at=datetime(2026, 7, 17, tzinfo=UTC),
                last_error_code="udb.delivery_failed",
                acknowledgement=FaultSpoolAcknowledgement(
                    case_id=UUID("00000000-0000-0000-0000-000000000003"),
                    case_revision=4,
                    acknowledged_at=datetime(2026, 7, 16, tzinfo=UTC),
                ),
                policy_disposition=FaultSpoolPolicyDisposition(
                    disposition_id="policy:operator:alice",
                    actor_id="operator:alice",
                    reason_code="operator.reviewed",
                    disposed_at=datetime(2026, 7, 18, tzinfo=UTC),
                ),
            ),
        ],
    )
    set_router_for_cli(monkeypatch, router)

    result = CliRunner().invoke(app, ["fault-spool", "list", "--limit", "7", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "records": [
            {
                "record_id": "00000000-0000-0000-0000-000000000002",
                "delivery_kind": "occurrence",
                "state": "discarded_by_policy",
                "attempt_count": 3,
                "next_attempt_at": "2026-07-17T00:00:00Z",
                "last_error_code": "udb.delivery_failed",
                "acknowledgement": {
                    "case_id": "00000000-0000-0000-0000-000000000003",
                    "case_revision": 4,
                    "acknowledged_at": "2026-07-16T00:00:00Z",
                },
                "policy_disposition": {
                    "disposition_id": "policy:operator:alice",
                    "actor_id": "operator:alice",
                    "reason_code": "operator.reviewed",
                    "disposed_at": "2026-07-18T00:00:00Z",
                },
            }
        ]
    }
    assert calls == ["list:7", "close"]


def test_fault_spool_records_cli_closes_once_when_router_rpc_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    set_router_for_cli(
        monkeypatch,
        FaultSpoolRouterFake(
            calls,
            list_error=RuntimeError("Router RPC unavailable; bearer=operator-secret"),
        ),
    )

    result = CliRunner().invoke(app, ["fault-spool", "list", "--json"])

    assert result.exit_code == 1
    assert isinstance(result.exception, RuntimeError)
    assert result.output == ""
    assert str(result.exception) == "Router RPC unavailable; bearer=operator-secret"
    assert calls == ["list:20", "close"]


def test_fault_spool_status_cli_remains_read_only_and_emits_allowed_schema(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    set_router_for_cli(
        monkeypatch,
        FaultSpoolRouterFake(
            calls,
            status=FaultSpoolOperatorStatus(
                enabled=True,
                status=FaultSpoolStatus(
                    pending_count=1,
                    replayed_count=2,
                    poison_count=3,
                    discarded_by_policy_count=4,
                    oldest_pending_age_seconds=5,
                    capacity_state="available",
                    last_error_code="udb.delivery_failed",
                ),
            ),
        ),
    )

    result = CliRunner().invoke(app, ["fault-spool", "status", "--json"])

    assert result.exit_code == 0, result.output
    assert json.loads(result.output) == {
        "enabled": True,
        "status": {
            "pending_count": 1,
            "replayed_count": 2,
            "poison_count": 3,
            "discarded_by_policy_count": 4,
            "oldest_pending_age_seconds": 5,
            "capacity_state": "available",
            "last_error_code": "udb.delivery_failed",
        },
    }
    assert calls == ["status", "close"]


def test_fault_spool_cli_help_exposes_only_read_only_commands() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["fault-spool", "--help"])

    assert result.exit_code == 0, result.output
    assert "status" in result.output
    assert "list" in result.output

    for command in ("replay", "discard", "purge-terminal"):
        disabled = runner.invoke(app, ["fault-spool", command, "--json"])

        assert disabled.exit_code == 2, disabled.output
        assert "No such command" in disabled.output
