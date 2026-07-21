"""CLI proof for the authorized Router-local FaultSpool read surface."""

from __future__ import annotations

from contextunity.cli.main import app
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorStatus,
    FaultSpoolStatus,
)
from typer.testing import CliRunner


class _Router:
    async def get_fault_spool_status(self) -> FaultSpoolOperatorStatus:
        return FaultSpoolOperatorStatus(
            enabled=True,
            status=FaultSpoolStatus(
                pending_count=1,
                replayed_count=0,
                poison_count=0,
                discarded_by_policy_count=0,
                oldest_pending_age_seconds=2,
                capacity_state="available",
                last_error_code="udb.delivery_failed",
            ),
        )

    async def close(self) -> None:
        return None


class _RouterClient:
    def router(self) -> _Router:
        return _Router()


def test_fault_spool_status_cli_uses_tenant_free_router_projection(monkeypatch) -> None:
    monkeypatch.setattr(
        "contextunity.cli.commands.fault_spool._client",
        lambda *_: _RouterClient(),
    )

    result = CliRunner().invoke(app, ["fault-spool", "status", "--json"])

    assert result.exit_code == 0, result.stdout
    assert '"pending_count": 1' in result.stdout
    assert "tenant_id" not in result.stdout
