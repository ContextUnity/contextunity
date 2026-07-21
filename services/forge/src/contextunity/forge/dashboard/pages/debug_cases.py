"""Distinct Forge dashboard views over Brain-owned UDB DebugCases."""

from __future__ import annotations

from typing import Protocol, TypedDict
from uuid import UUID

from contextunity.core.udb import DebugCase, DebugCaseDetail, DebugCaseQuery, DebugCaseState
from grid_view_spec.types.actions import GridViewLinkAction
from grid_view_spec.types.content import GridViewTemplate
from grid_view_spec.types.header import GridViewHeader
from grid_view_spec.types.json import JsonObject
from grid_view_spec.types.layout import GridViewArea, GridViewLayout
from grid_view_spec.types.spec import GridViewSpec
from grid_view_spec.types.table_v2 import GridViewColumn, GridViewTable
from grid_view_spec.types.toolbar import GridViewCounter, GridViewToolbar

from contextunity.forge.dashboard.json_convert import json_object_row, to_json_object


class DebugCasesContext(TypedDict):
    cases: list[DebugCase]
    tenant_id: str
    state: DebugCaseState | None
    minimum_fault_count: int
    trace_id: str
    graph_run_id: str
    recurring: bool
    limit: int


class DebugCaseDetailContext(TypedDict):
    tenant_id: str
    case_id: str
    detail: JsonObject


class _DebugCaseReader(Protocol):
    async def query_debug_cases(
        self, *, tenant_id: str, query: DebugCaseQuery
    ) -> list[DebugCase]: ...

    async def query_recurring_faults(
        self, *, tenant_id: str, query: DebugCaseQuery
    ) -> list[DebugCase]: ...

    async def get_debug_case_detail(
        self, *, tenant_id: str, case_id: str, history_limit: int
    ) -> DebugCaseDetail: ...


async def debug_cases_context(
    *,
    tenant_id: str,
    state: DebugCaseState | None,
    minimum_fault_count: int,
    trace_id: str | None,
    graph_run_id: str | None,
    recurring: bool,
    limit: int,
    client: _DebugCaseReader | None = None,
) -> DebugCasesContext:
    """Load one bounded list; Brain owns auth, tenancy and storage access."""
    query = DebugCaseQuery(
        state=state,
        minimum_fault_count=minimum_fault_count,
        trace_id=UUID(trace_id) if trace_id else None,
        graph_run_id=UUID(graph_run_id) if graph_run_id else None,
        limit=limit,
    )
    if client is None:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        async with BrainAdminClient() as owned:
            cases = (
                await owned.query_recurring_faults(tenant_id=tenant_id, query=query)
                if recurring
                else await owned.query_debug_cases(tenant_id=tenant_id, query=query)
            )
    else:
        cases = (
            await client.query_recurring_faults(tenant_id=tenant_id, query=query)
            if recurring
            else await client.query_debug_cases(tenant_id=tenant_id, query=query)
        )
    return {
        "cases": cases,
        "tenant_id": tenant_id,
        "state": state,
        "minimum_fault_count": minimum_fault_count,
        "trace_id": trace_id or "",
        "graph_run_id": graph_run_id or "",
        "recurring": recurring,
        "limit": limit,
    }


async def debug_case_detail_context(
    *,
    tenant_id: str,
    case_id: str,
    history_limit: int,
    client: _DebugCaseReader | None = None,
) -> DebugCaseDetailContext:
    """Load one bounded detail projection without a storage/exporter fallback."""
    if client is None:
        from contextunity.forge.data.brain_admin_client import BrainAdminClient

        async with BrainAdminClient() as owned:
            detail = await owned.get_debug_case_detail(
                tenant_id=tenant_id,
                case_id=case_id,
                history_limit=history_limit,
            )
    else:
        detail = await client.get_debug_case_detail(
            tenant_id=tenant_id,
            case_id=case_id,
            history_limit=history_limit,
        )
    return {
        "tenant_id": tenant_id,
        "case_id": case_id,
        "detail": to_json_object(detail.model_dump(mode="json")),
    }


def debug_case_rows(cases: list[DebugCase]) -> list[JsonObject]:
    """Render only the closed aggregate fields used by the list view."""
    return [
        json_object_row(
            case_id=str(case.case_id),
            tenant_id=case.tenant_id,
            state=case.state,
            operation_kind=case.operation_kind,
            fault_count=case.fault_count,
            success_count=case.success_count,
            q_error=case.q_error,
            case_revision=case.case_revision,
            last_occurred_at=case.last_occurred_at.isoformat(),
        )
        for case in cases
    ]


def build_debug_cases_spec(ctx: DebugCasesContext) -> GridViewSpec:
    """Build the distinct DebugCase list table."""
    header_id = "debug_cases_header"
    toolbar_id = "debug_cases_toolbar"
    table_id = "debug_cases_table"
    return GridViewSpec(
        id="forge_debug_cases",
        blocks=(
            GridViewHeader(
                id=header_id,
                title="Debug Cases",
                subtitle=f"Brain UDB · {len(ctx['cases'])} bounded results",
                presentation="plain",
            ),
            GridViewToolbar(
                id=toolbar_id,
                target=table_id,
                counters=(
                    GridViewCounter(
                        id="debug_cases_count",
                        label="Results",
                        value=len(ctx["cases"]),
                    ),
                ),
            ),
            GridViewTable(
                id=table_id,
                backend="simple",
                columns=(
                    GridViewColumn(id="case_id", label="Case", field="case_id"),
                    GridViewColumn(id="tenant_id", label="Tenant", field="tenant_id"),
                    GridViewColumn(id="state", label="State", field="state"),
                    GridViewColumn(id="operation_kind", label="Operation", field="operation_kind"),
                    GridViewColumn(
                        id="fault_count",
                        label="Faults",
                        field="fault_count",
                        type="number",
                        align="right",
                    ),
                    GridViewColumn(id="q_error", label="q_error", field="q_error", align="right"),
                    GridViewColumn(
                        id="last_occurred_at",
                        label="Last occurrence",
                        field="last_occurred_at",
                        type="datetime",
                    ),
                ),
                row_action=GridViewLinkAction(
                    id="debug_case_row",
                    label="",
                    href="/debug-cases/{case_id}/?tenant_id={tenant_id}",
                ),
                empty_message="No DebugCases matched the bounded query.",
                striped=True,
            ),
        ),
        layout=GridViewLayout(
            root=GridViewArea(
                id="root",
                type="stack",
                blocks=(header_id,),
                areas=(
                    GridViewArea(
                        id="debug_cases_card",
                        type="table-card",
                        blocks=(toolbar_id, table_id),
                    ),
                ),
            )
        ),
    )


def build_debug_case_detail_spec(ctx: DebugCaseDetailContext) -> GridViewSpec:
    """Build one template-backed bounded case-history view."""
    header_id = "debug_case_detail_header"
    body_id = "debug_case_detail_body"
    return GridViewSpec(
        id="forge_debug_case_detail",
        blocks=(
            GridViewHeader(
                id=header_id,
                title="DebugCase Detail",
                subtitle=ctx["case_id"],
                presentation="plain",
            ),
            GridViewTemplate(
                id=body_id,
                mode="file",
                template="dashboard/grid_templates/debug_case_detail_body.html",
                context=to_json_object(ctx),
            ),
        ),
        layout=GridViewLayout(
            root=GridViewArea(id="root", type="stack", blocks=(header_id, body_id))
        ),
    )


__all__ = [
    "DebugCaseDetailContext",
    "DebugCasesContext",
    "build_debug_case_detail_spec",
    "build_debug_cases_spec",
    "debug_case_detail_context",
    "debug_case_rows",
    "debug_cases_context",
]
