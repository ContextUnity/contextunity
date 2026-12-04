"""Authorized, read-only operator views over Brain-owned UDB DebugCases."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated
from uuid import UUID

import typer
from contextunity.cli.client import CLIClient
from contextunity.cli.feature_gates import FeatureGateGroup
from contextunity.core.udb import DebugCase, DebugCaseQuery, DebugCaseState
from rich.console import Console
from rich.table import Table

debug_app = typer.Typer(
    name="debug",
    cls=FeatureGateGroup,
    help="Inspect Brain-owned DebugCases through the typed SDK.",
    no_args_is_help=True,
)
console = Console()


def _client(
    *,
    profile: str | None,
    tenant: str,
    url: str | None,
    token: str | None,
) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@debug_app.command("cases")
def debug_cases(
    tenant: Annotated[str, typer.Option("--tenant", "-t")],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    state: Annotated[DebugCaseState | None, typer.Option("--state")] = None,
    minimum_fault_count: Annotated[int, typer.Option("--minimum-fault-count", min=1)] = 1,
    trace_id: Annotated[UUID | None, typer.Option("--trace-id")] = None,
    graph_run_id: Annotated[UUID | None, typer.Option("--graph-run-id")] = None,
    recurring: Annotated[bool, typer.Option("--recurring")] = False,
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """List bounded tenant-scoped DebugCases, optionally linked to a Trace/run."""
    asyncio.run(
        _debug_cases_impl(
            tenant=tenant,
            profile=profile,
            url=url,
            token=token,
            state=state,
            minimum_fault_count=minimum_fault_count,
            trace_id=trace_id,
            graph_run_id=graph_run_id,
            recurring=recurring,
            limit=limit,
            as_json=as_json,
        )
    )


async def _debug_cases_impl(
    *,
    tenant: str,
    profile: str | None,
    url: str | None,
    token: str | None,
    state: DebugCaseState | None,
    minimum_fault_count: int,
    trace_id: UUID | None,
    graph_run_id: UUID | None,
    recurring: bool,
    limit: int,
    as_json: bool,
) -> None:
    brain = _client(profile=profile, tenant=tenant, url=url, token=token).brain()
    query = DebugCaseQuery(
        state=state,
        minimum_fault_count=minimum_fault_count,
        trace_id=trace_id,
        graph_run_id=graph_run_id,
        limit=limit,
    )
    try:
        cases = (
            await brain.query_recurring_faults(query, tenant_id=tenant)
            if recurring
            else await brain.query_debug_cases(query, tenant_id=tenant)
        )
    finally:
        await brain.close()
    _render_cases(cases, as_json=as_json)


@debug_app.command("case")
def debug_case(
    case_id: Annotated[UUID, typer.Argument()],
    tenant: Annotated[str, typer.Option("--tenant", "-t")],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    history_limit: Annotated[int, typer.Option("--history-limit", min=1, max=100)] = 20,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show one DebugCase and bounded, raw-content-free history."""
    asyncio.run(
        _debug_case_impl(
            case_id=case_id,
            tenant=tenant,
            profile=profile,
            url=url,
            token=token,
            history_limit=history_limit,
            as_json=as_json,
        )
    )


async def _debug_case_impl(
    *,
    case_id: UUID,
    tenant: str,
    profile: str | None,
    url: str | None,
    token: str | None,
    history_limit: int,
    as_json: bool,
) -> None:
    brain = _client(profile=profile, tenant=tenant, url=url, token=token).brain()
    try:
        detail = await brain.get_debug_case_detail(
            case_id,
            tenant_id=tenant,
            history_limit=history_limit,
        )
    finally:
        await brain.close()
    payload = detail.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print_json(json.dumps(payload))


def _render_cases(cases: list[DebugCase], *, as_json: bool) -> None:
    payload = {"cases": [case.model_dump(mode="json") for case in cases]}
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    table = Table(title="DebugCases")
    table.add_column("Case ID", style="cyan")
    table.add_column("State", style="green")
    table.add_column("Operation")
    table.add_column("Faults", justify="right")
    table.add_column("q_error", justify="right")
    for case in cases:
        table.add_row(
            str(case.case_id),
            case.state,
            case.operation_kind,
            str(case.fault_count),
            f"{case.q_error:.3f}",
        )
    console.print(table)


__all__ = ["debug_app"]
