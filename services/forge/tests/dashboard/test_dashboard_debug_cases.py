"""Forge dashboard renders distinct bounded DebugCase views via Brain."""

from __future__ import annotations

import ast
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from contextunity.core.narrowing import as_json_dict, as_str
from contextunity.core.types import is_object_tuple
from contextunity.core.udb import (
    DebugCase,
    DebugCaseDetail,
    DebugCaseOccurrenceView,
    DebugCaseQuery,
    UdbComparisonKey,
)
from grid_view_spec.types.result import GridViewPolicy
from grid_view_spec.validate.validate import validate_spec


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


class _Client:
    async def query_debug_cases(self, *, tenant_id: str, query: DebugCaseQuery) -> list[DebugCase]:
        assert tenant_id == "acme"
        assert query.limit == 25
        return [_case()]

    async def query_recurring_faults(
        self, *, tenant_id: str, query: DebugCaseQuery
    ) -> list[DebugCase]:
        raise AssertionError("recurring query was not requested")

    async def get_debug_case_detail(
        self, *, tenant_id: str, case_id: str, history_limit: int
    ) -> DebugCaseDetail:
        assert (tenant_id, case_id, history_limit) == (
            "acme",
            "11111111-1111-4111-8111-111111111111",
            20,
        )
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


@pytest.mark.asyncio
async def test_debug_case_contexts_and_specs_use_closed_brain_models() -> None:
    from contextunity.forge.dashboard.pages.debug_cases import (
        build_debug_case_detail_spec,
        build_debug_cases_spec,
        debug_case_detail_context,
        debug_case_rows,
        debug_cases_context,
    )

    client = _Client()
    listing = await debug_cases_context(
        client=client,
        tenant_id="acme",
        state=None,
        minimum_fault_count=1,
        trace_id="33333333-3333-4333-8333-333333333333",
        graph_run_id=None,
        recurring=False,
        limit=25,
    )
    detail = await debug_case_detail_context(
        client=client,
        tenant_id="acme",
        case_id="11111111-1111-4111-8111-111111111111",
        history_limit=20,
    )

    assert as_str(debug_case_rows(listing["cases"])[0].get("case_id")) == str(_case().case_id)
    occurrences = detail["detail"].get("occurrences")
    assert is_object_tuple(occurrences)
    assert as_json_dict(occurrences[0])["trace_id"] == ("33333333-3333-4333-8333-333333333333")
    policy = GridViewPolicy(allow_template_file=True)
    assert validate_spec(build_debug_cases_spec(listing), policy=policy).ok
    assert validate_spec(build_debug_case_detail_spec(detail), policy=policy).ok


@pytest.mark.asyncio
async def test_trace_builder_rejects_unbacked_service_filter() -> None:
    from contextunity.forge.dashboard.pages.builders import traces_search_context

    with pytest.raises(ValueError, match="service filter is unsupported"):
        await traces_search_context(service="router")


@pytest.mark.asyncio
async def test_brain_unavailable_propagates_without_fallback() -> None:
    from contextunity.core.exceptions import PlatformServiceError

    from contextunity.forge.dashboard.pages.debug_cases import debug_cases_context

    class _Unavailable(_Client):
        async def query_debug_cases(
            self, *, tenant_id: str, query: DebugCaseQuery
        ) -> list[DebugCase]:
            raise PlatformServiceError("Brain unavailable")

    with pytest.raises(PlatformServiceError, match="Brain unavailable"):
        await debug_cases_context(
            client=_Unavailable(),
            tenant_id="acme",
            state=None,
            minimum_fault_count=1,
            trace_id=None,
            graph_run_id=None,
            recurring=False,
            limit=20,
        )


def test_forge_debug_surfaces_import_no_storage_redis_or_exporter_fallback() -> None:
    from contextunity.forge.cli import debug_case
    from contextunity.forge.dashboard.pages import debug_cases
    from contextunity.forge.data import brain_admin_client

    forbidden_prefixes = (
        "contextunity.brain.storage",
        "redis",
        "opentelemetry",
        "langfuse",
    )
    for module in (debug_case, debug_cases, brain_admin_client):
        module_path = module.__file__
        assert module_path is not None
        source = Path(module_path).read_text(encoding="utf-8")
        tree = ast.parse(source)
        imported = {
            node.module
            for node in ast.walk(tree)
            if isinstance(node, ast.ImportFrom) and node.module is not None
        }
        assert not {name for name in imported if name.startswith(forbidden_prefixes)}, (
            module.__name__
        )


def test_trace_and_debug_case_templates_link_only_by_typed_refs() -> None:
    from contextunity.forge.dashboard import jinja_env

    template_root = Path(jinja_env.__file__).parent / "templates/dashboard/grid_templates"
    trace_template = (template_root / "trace_detail_body.html").read_text(encoding="utf-8")
    case_template = (template_root / "debug_case_detail_body.html").read_text(encoding="utf-8")
    assert "url_for('debug_cases')" in trace_template
    assert "trace_id=" in trace_template
    assert "url_for('trace_detail'" in case_template
    assert "query_events" not in trace_template + case_template
