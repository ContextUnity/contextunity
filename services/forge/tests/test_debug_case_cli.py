"""Forge DebugCase CLI uses only bounded Brain-owned read contracts."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from contextunity.core.udb import (
    DebugCase,
    DebugCaseDetail,
    DebugCaseOccurrenceView,
    DebugCaseQuery,
    UdbComparisonKey,
)
from typer.testing import CliRunner

from contextunity.forge.cli.app import app


def _case() -> DebugCase:
    return DebugCase(
        case_id=UUID("11111111-1111-4111-8111-111111111111"),
        tenant_id="acme",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint="a" * 64,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        policy_version="contextunity.error-evidence/v1",
        comparison_key=UdbComparisonKey(
            tenant_id="acme",
            operation_kind="brain_search",
            capability_class="brain:search",
        ),
        state="open",
        fault_count=2,
        success_count=0,
        q_error=0.75,
        case_revision=2,
        first_occurred_at=datetime(2026, 7, 20, 10, 0, tzinfo=UTC),
        last_occurred_at=datetime(2026, 7, 20, 10, 1, tzinfo=UTC),
    )


class _DebugClient:
    calls: list[tuple[str, object]] = []

    async def __aenter__(self) -> "_DebugClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, traceback: object) -> None:
        return None

    async def query_debug_cases(self, *, tenant_id: str, query: DebugCaseQuery) -> list[DebugCase]:
        self.calls.append(("cases", (tenant_id, query)))
        return [_case()]

    async def query_recurring_faults(
        self, *, tenant_id: str, query: DebugCaseQuery
    ) -> list[DebugCase]:
        self.calls.append(("recurring", (tenant_id, query)))
        return [_case()]

    async def get_debug_case_detail(
        self, *, tenant_id: str, case_id: str, history_limit: int
    ) -> DebugCaseDetail:
        self.calls.append(("detail", (tenant_id, case_id, history_limit)))
        return DebugCaseDetail(
            case=_case(),
            occurrences=(
                DebugCaseOccurrenceView(
                    occurrence_id=UUID("22222222-2222-4222-8222-222222222222"),
                    fault_code="brain.search.unavailable",
                    trace_id=UUID("33333333-3333-4333-8333-333333333333"),
                    graph_run_id=None,
                    node_id=None,
                    step_id=None,
                    occurred_at=datetime(2026, 7, 20, 10, 0, tzinfo=UTC),
                ),
            ),
        )


def test_debug_cases_list_and_detail_are_bounded_brain_reads(monkeypatch) -> None:
    _DebugClient.calls = []
    monkeypatch.setattr(
        "contextunity.forge.data.brain_admin_client.BrainAdminClient",
        _DebugClient,
    )
    runner = CliRunner()

    listed = runner.invoke(
        app,
        [
            "debug-cases",
            "--tenant",
            "acme",
            "--trace-id",
            "33333333-3333-4333-8333-333333333333",
            "--limit",
            "5",
            "--json",
        ],
    )
    assert listed.exit_code == 0, listed.stdout
    assert '"case_id": "11111111-1111-4111-8111-111111111111"' in listed.stdout

    detail = runner.invoke(
        app,
        [
            "debug-case",
            "11111111-1111-4111-8111-111111111111",
            "--tenant",
            "acme",
            "--history-limit",
            "7",
            "--json",
        ],
    )
    assert detail.exit_code == 0, detail.stdout
    assert '"trace_id": "33333333-3333-4333-8333-333333333333"' in detail.stdout
    assert [call[0] for call in _DebugClient.calls] == ["cases", "detail"]
    _, (_, query) = _DebugClient.calls[0]
    assert isinstance(query, DebugCaseQuery)
    assert query.limit == 5
