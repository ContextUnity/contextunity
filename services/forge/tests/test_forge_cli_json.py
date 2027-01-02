"""Forge CLI ``--json`` stdout is lossless and its human output stays complete."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
import typer
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.sdk.clients.router.fault_spool_models import (
    FaultSpoolOperatorRecord,
    FaultSpoolOperatorStatus,
    FaultSpoolStatus,
)
from contextunity.core.service_health import (
    ServiceHealthTarget,
    ServiceHealthView,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.reader import ServiceHealthReader
from contextunity.core.udb import (
    DebugCase,
    DebugCaseDetail,
    DebugCaseOccurrenceView,
    UdbComparisonKey,
)
from typer.core import TyperGroup
from typer.main import get_command
from typer.testing import CliRunner

from contextunity.forge import __main__ as forge_main
from contextunity.forge.cli.app import app
from contextunity.forge.data import brain_admin_client, router_fault_spool_client

_MARKUP = r"[bold]x[/bold] [red]fail[/red] [link=https://example.com]click[/link] \[brackets] é "
_TEXT = _MARKUP + '"quoted" \\ line\nbreak ' + "long words " * 30
# Typed wire models cap free text at 128 characters, still past the 120-column boundary.
_BOUNDED = (_MARKUP + "w" * 128)[:128]
_ID = UUID("11111111-1111-4111-8111-111111111111")
_AT = datetime(2026, 7, 20, 10, 0, tzinfo=UTC)
_ROW = {"id": _TEXT, "role": "op7", "trace_count": 4242, "nested": {"items": [_TEXT, None, 1.5]}}
_ANALYTICS = {"run": _ID, "at": _AT, "path": Path("/a/[bold]b")}
_HEALTH = (
    ServiceHealthView(
        identity=ServiceRuntimeIdentity(
            environment="local",
            service="forge",
            instance="default",
            runtime_id=_ID,
            target=ServiceHealthTarget(transport="http", health_path="/healthz"),
        ),
        liveness="serving",
        degradation="unknown",
    ),
    ServiceHealthView(identity=None, liveness="unreachable", degradation="unknown"),
)
_CASE = DebugCase(
    case_id=_ID,
    tenant_id=_BOUNDED,
    fingerprint_version="contextunity.udb-fingerprint/v1",
    fingerprint="a" * 64,
    fault_class="upstream_fault",
    operation_kind="brain_search",
    policy_version="contextunity.error-evidence/v1",
    comparison_key=UdbComparisonKey(
        tenant_id=_BOUNDED, operation_kind="brain_search", capability_class="brain:search"
    ),
    state="open",
    fault_count=2,
    success_count=0,
    q_error=0.75,
    case_revision=2,
    first_occurred_at=_AT,
    last_occurred_at=_AT,
)
_OCCURRENCE = DebugCaseOccurrenceView(
    occurrence_id=_ID, fault_code="brain.search.unavailable", trace_id=_ID, occurred_at=_AT
)
_DETAIL = DebugCaseDetail(case=_CASE, occurrences=(_OCCURRENCE,))
_DETAIL_NO_TRACES = DebugCaseDetail(case=_CASE)
_SPOOL_STATUS = FaultSpoolOperatorStatus(
    enabled=True,
    status=FaultSpoolStatus(
        pending_count=1,
        replayed_count=0,
        poison_count=0,
        discarded_by_policy_count=0,
        capacity_state="available",
        last_error_code=_BOUNDED,
    ),
)
_SPOOL_RECORD = FaultSpoolOperatorRecord(
    record_id=_ID,
    delivery_kind="occurrence",
    state="pending",
    attempt_count=1,
    next_attempt_at=_AT,
    last_error_code=_BOUNDED,
)


@dataclass(frozen=True)
class _Scenario:
    """One command, its upstream replies, and its machine and human renderings."""

    args: tuple[str, ...]
    replies: Mapping[str, object]
    payload: object
    human_expected: tuple[str, ...]
    human_absent: tuple[str, ...] = ()


_STATUS_JSON = {
    "analytics": {"run": str(_ID), "at": str(_AT), "path": "/a/[bold]b"},
    "tenant_filter": _TEXT,
    "service_health": [view.model_dump(mode="json") for view in _HEALTH],
}
_CASES_JSON = {"cases": [_CASE.model_dump(mode="json")]}
_STATUS_ARGS = ("status", "--tenant", _TEXT)
_CASES_ARGS = ("debug-cases", "--tenant", "acme")
_CASE_ARGS = ("debug-case", str(_ID), "--tenant", "acme")
_CONVERSATION_ARGS = ("conversations", "--tenant", "acme", "--user", "u1")
_SCENARIOS = {
    "status": _Scenario(
        _STATUS_ARGS,
        {"list_tenants": [_ROW], "get_analytics_summary": _ANALYTICS},
        {"tenants": [_ROW], **_STATUS_JSON},
        ("Forge Status", "ONLINE", "forge/default", "Trace count", "4242"),
    ),
    "status-empty": _Scenario(
        _STATUS_ARGS,
        {"list_tenants": [], "get_analytics_summary": _ANALYTICS},
        {"tenants": [], **_STATUS_JSON},
        ("Forge Status", "ONLINE", "Tenants", "Traces (window)"),
        ("Trace count",),
    ),
    "traces": _Scenario(
        ("traces",),
        {"admin_search_traces": {"traces": [_ROW], "total": 1}},
        {"traces": [_ROW], "total": 1},
        ("Traces", "words", "Total: 1"),
    ),
    "traces-empty": _Scenario(
        ("traces",),
        {"admin_search_traces": {"traces": [], "total": 0}},
        {"traces": [], "total": 0},
        ("Traces", "Total: 0"),
        ("words",),
    ),
    "traces-session": _Scenario(
        ("traces", "--session", _TEXT),
        {"get_session_traces": [_ROW]},
        {"traces": [_ROW], "session_id": _TEXT, "total": 1},
        ("Traces", "words", "Total: 1"),
    ),
    "memory": _Scenario(
        ("memory", "--tenant", _TEXT),
        {"admin_get_memory_layer_stats": _ROW},
        {"layer_stats": _ROW, "tenant": _TEXT},
        ("Memory Layer Stats", "trace_count", "4242"),
    ),
    "fault-spool-status": _Scenario(
        ("fault-spool-status",),
        {"get_status": _SPOOL_STATUS},
        _SPOOL_STATUS.model_dump(mode="json"),
        ('"enabled": true', '"capacity_state": "available"'),
    ),
    "fault-spool-records": _Scenario(
        ("fault-spool-records",),
        {"list_records": [_SPOOL_RECORD]},
        {"records": [_SPOOL_RECORD.model_dump(mode="json")]},
        ('"records"', '"delivery_kind": "occurrence"'),
    ),
    "fault-spool-records-empty": _Scenario(
        ("fault-spool-records",), {"list_records": []}, {"records": []}, ('"records": []',)
    ),
    "conversations": _Scenario(
        _CONVERSATION_ARGS,
        {"query_conversation_history": [_ROW]},
        [_ROW],
        ("Conversation History", "op7"),
    ),
    "conversations-empty": _Scenario(
        _CONVERSATION_ARGS,
        {"query_conversation_history": []},
        [],
        ("Conversation History",),
        ("op7",),
    ),
    "debug-cases": _Scenario(
        _CASES_ARGS, {"query_debug_cases": [_CASE]}, _CASES_JSON, ("DebugCases", "open")
    ),
    "debug-cases-recurring": _Scenario(
        (*_CASES_ARGS, "--recurring"),
        {"query_recurring_faults": [_CASE]},
        _CASES_JSON,
        ("DebugCases", "open"),
    ),
    "debug-cases-recurring-empty": _Scenario(
        (*_CASES_ARGS, "--recurring"),
        {"query_recurring_faults": []},
        {"cases": []},
        ("DebugCases",),
        ("open",),
    ),
    "debug-case": _Scenario(
        _CASE_ARGS,
        {"get_debug_case_detail": _DETAIL},
        _DETAIL.model_dump(mode="json"),
        ("DebugCase", "open", "Trace refs:", str(_ID)),
    ),
    "debug-case-no-traces": _Scenario(
        _CASE_ARGS,
        {"get_debug_case_detail": _DETAIL_NO_TRACES},
        _DETAIL_NO_TRACES.model_dump(mode="json"),
        ("DebugCase", "open"),
        ("Trace refs:",),
    ),
}
_COLOR = {"FORCE_COLOR": "1", "TERM": "xterm-256color", "NO_COLOR": ""}


@pytest.mark.parametrize("scenario", _SCENARIOS.values(), ids=_SCENARIOS.keys())
def test_forge_cli_json_round_trips_and_human_output_still_renders(
    scenario: _Scenario, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    client = AsyncMock()
    client.configure_mock(**{f"{k}.return_value": v for k, v in scenario.replies.items()})
    client.__aenter__.return_value = client
    monkeypatch.setattr(ServiceHealthReader, "read", AsyncMock(return_value=_HEALTH))
    monkeypatch.setattr(brain_admin_client, "BrainAdminClient", lambda: client)
    monkeypatch.setattr(router_fault_spool_client, "RouterFaultSpoolClient", lambda: client)
    runner = CliRunner(env={"COLUMNS": "40", "FORCE_COLOR": None})

    machine = runner.invoke(app, [*scenario.args, "--json"], env=_COLOR, color=True)
    human = runner.invoke(app, scenario.args)

    assert machine.exit_code == 0, machine.output
    assert json_loads(machine.stdout) == scenario.payload
    assert machine.stdout == json_dumps(scenario.payload, indent=2) + "\n"
    assert human.exit_code == 0, human.output
    assert [token for token in scenario.human_expected if token not in human.stdout] == []
    assert [token for token in scenario.human_absent if token in human.stdout] == []

    monkeypatch.setattr(forge_main, "_run_http", lambda: pytest.fail("started the HTTP server"))
    monkeypatch.setattr(sys, "argv", ["contextunity-forge", *scenario.args, "--json"])
    with pytest.raises(SystemExit) as stopped:
        forge_main.main()
    assert (stopped.value.code, capsys.readouterr().out) == (0, machine.stdout)


def test_entrypoint_routes_registered_names_to_the_cli_and_the_rest_to_http(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started: list[str] = []
    monkeypatch.setattr(forge_main, "_run_cli", lambda: started.append("cli"))
    monkeypatch.setattr(forge_main, "_run_http", lambda: started.append("http"))

    def route(*args: str) -> str:
        monkeypatch.setattr(sys, "argv", ["contextunity-forge", *args])
        forge_main.main()
        return started.pop()

    group = get_command(app)
    assert isinstance(group, TyperGroup)
    assert set(group.commands) == {scenario.args[0] for scenario in _SCENARIOS.values()}
    assert {route(name) for name in group.commands} == {"cli"}
    assert route("serve") == "http"

    scratch = typer.Typer()
    _ = scratch.command()(get_command)  # named after the function
    scratch.add_typer(typer.Typer(name="named"))
    scratch.add_typer(typer.Typer(name="old"), name="new")
    monkeypatch.setattr(sys.modules["contextunity.forge.cli.app"], "app", scratch)
    assert [route(name) for name in ("get-command", "named", "new")] == ["cli"] * 3
    assert [route(name) for name in ("get_command", "old", "debug-cases")] == ["http"] * 3
    monkeypatch.setitem(sys.modules, "contextunity.forge.cli.app", None)
    assert route() == "http"  # the HTTP server starts without the CLI modules
