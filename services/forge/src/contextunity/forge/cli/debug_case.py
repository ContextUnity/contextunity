"""Forge CLI — bounded UDB DebugCase inspection through Brain authority."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated
from uuid import UUID

import typer
from contextunity.core.udb import DebugCase, DebugCaseQuery, DebugCaseState
from rich.console import Console
from rich.table import Table

console = Console()


async def _debug_cases_impl(
    *,
    tenant_id: str,
    state: DebugCaseState | None,
    minimum_fault_count: int,
    trace_id: UUID | None,
    graph_run_id: UUID | None,
    recurring: bool,
    limit: int,
    as_json: bool,
) -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    query = DebugCaseQuery(
        state=state,
        minimum_fault_count=minimum_fault_count,
        trace_id=trace_id,
        graph_run_id=graph_run_id,
        limit=limit,
    )
    async with BrainAdminClient() as client:
        cases = (
            await client.query_recurring_faults(tenant_id=tenant_id, query=query)
            if recurring
            else await client.query_debug_cases(tenant_id=tenant_id, query=query)
        )
    _render_cases(cases, as_json=as_json)


async def _debug_case_impl(
    *,
    tenant_id: str,
    case_id: str,
    history_limit: int,
    as_json: bool,
) -> None:
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    async with BrainAdminClient() as client:
        detail = await client.get_debug_case_detail(
            tenant_id=tenant_id,
            case_id=case_id,
            history_limit=history_limit,
        )
    payload = detail.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2, default=str))
        return
    case = detail.case
    table = Table(title="DebugCase")
    table.add_column("Case")
    table.add_column("State")
    table.add_column("Faults")
    table.add_column("Recoveries")
    table.add_column("History")
    table.add_column("q_error")
    table.add_row(
        str(case.case_id),
        case.state,
        str(case.fault_count),
        str(case.success_count),
        str(
            len(detail.occurrences)
            + len(detail.mitigations)
            + len(detail.recoveries)
            + len(detail.transitions)
        ),
        f"{case.q_error:.4f}",
    )
    console.print(table)
    trace_refs = sorted(
        {str(item.trace_id) for item in detail.occurrences if item.trace_id is not None}
    )
    if trace_refs:
        console.print("Trace refs: " + ", ".join(trace_refs))


def _render_cases(cases: list[DebugCase], *, as_json: bool) -> None:
    payload = {"cases": [case.model_dump(mode="json") for case in cases]}
    if as_json:
        console.print(json.dumps(payload, indent=2, default=str))
        return
    table = Table(title="DebugCases")
    table.add_column("Case")
    table.add_column("State")
    table.add_column("Operation")
    table.add_column("Faults")
    table.add_column("q_error")
    for case in cases:
        table.add_row(
            str(case.case_id),
            case.state,
            case.operation_kind,
            str(case.fault_count),
            f"{case.q_error:.4f}",
        )
    console.print(table)


def register(app: typer.Typer) -> object:
    @app.command("debug-cases")
    def debug_cases_cmd(
        tenant_id: Annotated[
            str,
            typer.Option("--tenant", "-t", help="Exact tenant scope validated by Brain."),
        ],
        state: Annotated[DebugCaseState | None, typer.Option("--state")] = None,
        minimum_fault_count: Annotated[
            int,
            typer.Option("--minimum-fault-count", min=1),
        ] = 1,
        trace_id: Annotated[UUID | None, typer.Option("--trace-id")] = None,
        graph_run_id: Annotated[UUID | None, typer.Option("--graph-run-id")] = None,
        recurring: Annotated[bool, typer.Option("--recurring")] = False,
        limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
        as_json: Annotated[bool, typer.Option("--json")] = False,
    ) -> None:
        """List bounded tenant-scoped DebugCases and typed Trace/run links."""
        asyncio.run(
            _debug_cases_impl(
                tenant_id=tenant_id,
                state=state,
                minimum_fault_count=minimum_fault_count,
                trace_id=trace_id,
                graph_run_id=graph_run_id,
                recurring=recurring,
                limit=limit,
                as_json=as_json,
            )
        )

    @app.command("debug-case")
    def debug_case_cmd(
        case_id: Annotated[str, typer.Argument(help="DebugCase UUID")],
        tenant_id: Annotated[
            str,
            typer.Option("--tenant", "-t", help="Exact tenant scope validated by Brain."),
        ],
        history_limit: Annotated[
            int,
            typer.Option("--history-limit", min=1, max=100),
        ] = 20,
        as_json: Annotated[
            bool,
            typer.Option("--json", help="Emit machine-readable JSON."),
        ] = False,
    ) -> None:
        """Inspect one case and bounded raw-content-free UDB history."""
        asyncio.run(
            _debug_case_impl(
                tenant_id=tenant_id,
                case_id=case_id,
                history_limit=history_limit,
                as_json=as_json,
            )
        )

    return debug_cases_cmd, debug_case_cmd


__all__ = ["register"]
