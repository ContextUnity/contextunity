"""Registered FastMCP Code Map freshness-preflight terminal contracts."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from types import SimpleNamespace
from typing import Literal

import pytest
from contextunity.core.narrowing import as_json_dict

from contextunity.forge.workspace import (
    code_map_currentness,
    code_map_request,
    code_map_service,
)
from contextunity.forge.workspace import service as workspace_service
from contextunity.forge.workspace.code_map_request import QueryDeadline
from contextunity.forge.workspace.contracts import CodeMapStaleResult
from contextunity.forge.workspace.exceptions import LocalEvidenceUnavailableError
from contextunity.forge.workspace.identity import LocalWorkspace

pytest_plugins = ("support.workspace_mcp_fixtures",)

_CODE_MAP_TOOLS = (
    "code_map_query",
    "code_map_explain",
    "code_map_inspect",
    "code_map_impact",
    "code_map_overview",
    "code_map_analyze",
)


def _arguments(tool_name: str, refresh: str) -> dict[str, object]:
    common = {"refresh": refresh}
    specific: dict[str, dict[str, object]] = {
        "code_map_query": {"operation": "query", "selector": "function:target"},
        "code_map_explain": {"selector": "function:target"},
        "code_map_inspect": {"selector": "function:target"},
        "code_map_impact": {"selector": "function:target"},
        "code_map_overview": {},
        "code_map_analyze": {"analysis_sql": "SELECT name FROM nodes"},
    }
    return {**specific[tool_name], **common}


@pytest.mark.asyncio
@pytest.mark.parametrize("error_type", (OSError, LocalEvidenceUnavailableError))
@pytest.mark.parametrize("refresh", ("auto", "force"))
@pytest.mark.parametrize("tool_name", _CODE_MAP_TOOLS)
async def test_registered_code_map_preflight_unavailability_is_terminal_before_execution(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[Exception],
    refresh: str,
    tool_name: str,
) -> None:
    """A failed auto/force preflight cannot admit any downstream Code Map stage."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_verification

    operation_calls: list[str] = []
    query_calls: list[str] = []
    enqueue_calls: list[str] = []
    activation_calls: list[str] = []
    projection_calls: list[dict[str, object]] = []

    for name in _CODE_MAP_TOOLS:
        original = getattr(workspace_service, name)

        @wraps(original)
        def operation_spy(*args: object, __name: str = name, **kwargs: object) -> object:
            del args, kwargs
            operation_calls.append(__name)
            raise AssertionError("Code Map operation ran after failed preflight")

        monkeypatch.setattr(workspace_service, name, operation_spy)

    def query_spy(*args: object, **kwargs: object) -> object:
        del args, kwargs
        query_calls.append("query_code_map")
        raise AssertionError("Code Map query ran after failed preflight")

    monkeypatch.setattr(code_map_service, "query_code_map", query_spy)

    def enqueue_spy(*args: object, **kwargs: object) -> object:
        del args, kwargs
        enqueue_calls.append("enqueue")
        raise AssertionError("Code Map refresh was enqueued after failed preflight")

    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", enqueue_spy)

    def activate_spy(*args: object, **kwargs: object) -> object:
        del args, kwargs
        activation_calls.append("activate")
        raise AssertionError("generation activated after failed preflight")

    monkeypatch.setattr(code_map_verification, "activate", activate_spy)

    def source_revision_spy(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("source fallback ran after failed preflight")

    monkeypatch.setattr(code_map_currentness, "source_revision", source_revision_spy)

    async def unavailable_verify(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise error_type("freshness capture failed")

    monkeypatch.setattr(code_map_verification, "verify", unavailable_verify)

    real_projection = code_map_currentness.freshness_unavailable_result

    def projection_spy(
        local_workspace: LocalWorkspace,
        *,
        operation: str,
        database: Path,
        error: LocalEvidenceUnavailableError,
        deadline: QueryDeadline,
    ) -> CodeMapStaleResult:
        projection_calls.append({"operation": operation, "error": error})
        return real_projection(
            local_workspace,
            operation=operation,
            database=database,
            error=error,
            deadline=deadline,
        )

    monkeypatch.setattr(code_map_currentness, "freshness_unavailable_result", projection_spy)

    async def forbidden_to_thread(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("operation thread ran after failed preflight")

    monkeypatch.setattr(
        code_map_request,
        "asyncio",
        SimpleNamespace(
            CancelledError=asyncio.CancelledError,
            create_task=asyncio.create_task,
            shield=asyncio.shield,
            to_thread=forbidden_to_thread,
        ),
    )

    expected_workspace_id = workspace_service.current_workspace().workspace_id
    mcp = FastMCP(f"preflight-{tool_name}-{refresh}-{error_type.__name__}")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        result = await client.call_tool(tool_name, _arguments(tool_name, refresh))

    assert result.structured_content is not None
    envelope = as_json_dict(result.structured_content)
    payload = as_json_dict(envelope["result"])
    stale = CodeMapStaleResult.model_validate(payload)
    assert stale.workspace_id == expected_workspace_id
    assert stale.index_state in {"missing", "stale"}
    assert stale.index_fingerprint == ""
    assert stale.refreshed is False
    assert stale.result_available is False
    assert stale.operation == (
        "query" if tool_name == "code_map_query" else tool_name.removeprefix("code_map_")
    )
    assert stale.result == {
        "status": "stale",
        "database_state": stale.index_state,
        "freshness_status": "unavailable",
        "refresh_required": True,
    }
    assert stale.refresh_warning_code == "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"
    assert stale.evidence_currentness != "unchecked_source"
    assert projection_calls and projection_calls[0]["operation"] == stale.operation
    assert isinstance(projection_calls[0]["error"], LocalEvidenceUnavailableError)
    assert operation_calls == []
    assert query_calls == []
    assert enqueue_calls == []
    assert activation_calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("refresh", ("auto", "force"))
async def test_registered_code_map_preflight_activates_real_generation_and_fences_source_race(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
    refresh: Literal["auto", "force"],
) -> None:
    """Registered auto/force calls activate a real certificate and fence source drift."""
    from fastmcp import Client, FastMCP
    from support.workspace_mcp_fixtures import build_code_map_for_test

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_verification
    from contextunity.forge.workspace.code_map_request import QueryRequest
    from contextunity.forge.workspace.code_map_verification import VerifiedGeneration

    source = workspace / "services" / "demo" / "target.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map_for_test(workspace_service)
    real_verify = code_map_verification.verify
    real_activate = code_map_verification.activate
    verification_calls: list[bool] = []
    activation_calls: list[bool] = []

    async def verify_then_change_source(
        local_workspace: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> VerifiedGeneration:
        generation = await real_verify(local_workspace, check=check, request=request)
        verification_calls.append(generation.source_current)
        source.write_text("def changed() -> None:\n    pass\n", encoding="utf-8")
        return generation

    def activate_spy(generation: VerifiedGeneration) -> object:
        activation_calls.append(generation.source_current)
        return real_activate(generation)

    monkeypatch.setattr(code_map_verification, "verify", verify_then_change_source)
    monkeypatch.setattr(code_map_verification, "activate", activate_spy)

    mcp = FastMCP(f"verified-generation-{refresh}")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        result = await client.call_tool(
            "code_map_query",
            {"operation": "query", "selector": "target", "refresh": refresh},
        )

    assert result.structured_content is not None
    payload = as_json_dict(as_json_dict(result.structured_content)["result"])
    assert verification_calls == [True]
    assert activation_calls == [True]
    assert payload["operation"] == "query"
    assert payload["status"] == "pending"
    assert payload["index_state"] == "stale"
    assert payload["result_available"] is False


@pytest.mark.asyncio
async def test_registered_code_map_preflight_cancellation_drains_before_any_operation(
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cancelling a blocked registered preflight drains it without admitting later stages."""
    from fastmcp import Client, FastMCP

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_verification
    from contextunity.forge.workspace.code_map_request import QueryRequest
    from contextunity.forge.workspace.exceptions import LocalEvidenceQueryTimeoutError

    preflight_started = asyncio.Event()
    preflight_drained = asyncio.Event()
    activation_calls: list[str] = []
    operation_calls: list[str] = []
    query_calls: list[str] = []
    enqueue_calls: list[str] = []
    original_operation = workspace_service.code_map_query

    async def blocked_verify(
        local_workspace: LocalWorkspace,
        *,
        check: Callable[[], None] | None = None,
        request: QueryRequest | None = None,
    ) -> object:
        del local_workspace, check
        assert request is not None
        preflight_started.set()
        while not request.deadline.cancelled:
            await asyncio.sleep(0)
        preflight_drained.set()
        raise LocalEvidenceQueryTimeoutError()

    def forbidden_activate(*args: object, **kwargs: object) -> object:
        del args, kwargs
        activation_calls.append("activate")
        raise AssertionError("cancelled preflight activated a generation")

    @wraps(original_operation)
    def forbidden_operation(*args: object, **kwargs: object) -> object:
        del args, kwargs
        operation_calls.append("operation")
        raise AssertionError("cancelled preflight ran a Code Map operation")

    def forbidden_query(*args: object, **kwargs: object) -> object:
        del args, kwargs
        query_calls.append("query")
        raise AssertionError("cancelled preflight queried the Code Map")

    def forbidden_enqueue(*args: object, **kwargs: object) -> object:
        del args, kwargs
        enqueue_calls.append("enqueue")
        raise AssertionError("cancelled preflight enqueued refresh work")

    monkeypatch.setattr(code_map_verification, "verify", blocked_verify)
    monkeypatch.setattr(code_map_verification, "activate", forbidden_activate)
    monkeypatch.setattr(workspace_service, "code_map_query", forbidden_operation)
    monkeypatch.setattr(code_map_service, "query_code_map", forbidden_query)
    monkeypatch.setattr(code_map_service, "_enqueue_code_map_refresh", forbidden_enqueue)

    mcp = FastMCP("cancelled-preflight")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        request = asyncio.create_task(
            client.call_tool(
                "code_map_query",
                {"operation": "query", "selector": "target", "refresh": "auto"},
            )
        )
        assert await asyncio.wait_for(preflight_started.wait(), timeout=1)
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request

    assert preflight_drained.is_set()
    assert activation_calls == []
    assert operation_calls == []
    assert query_calls == []
    assert enqueue_calls == []


@pytest.mark.asyncio
async def test_registered_code_map_refresh_never_bypasses_preflight_and_marks_stale_source_unchecked(  # noqa: E501
    workspace: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The explicit snapshot policy keeps serving stale indexed evidence without freshness work."""
    from fastmcp import Client, FastMCP
    from support.workspace_mcp_fixtures import build_code_map_for_test

    from contextunity.forge.lab.mcp.tools import workspace as workspace_tools
    from contextunity.forge.workspace import code_map_verification

    source = workspace / "packages" / "core" / "example.py"
    source.parent.mkdir(parents=True)
    source.write_text("def target() -> None:\n    pass\n", encoding="utf-8")
    build_code_map_for_test(workspace_service)

    async def unexpected_verify(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("refresh=never must bypass generation preflight")

    def unexpected_source_revision(*args: object, **kwargs: object) -> object:
        del args, kwargs
        raise AssertionError("refresh=never must not inspect live source")

    monkeypatch.setattr(code_map_verification, "verify", unexpected_verify)
    monkeypatch.setattr(code_map_currentness, "source_revision", unexpected_source_revision)

    mcp = FastMCP("refresh-never-unchecked-source")
    workspace_tools.register(mcp)
    async with Client(mcp) as client:
        result = await client.call_tool(
            "code_map_explain",
            {"selector": "function:target", "refresh": "never"},
        )

    assert result.structured_content is not None
    payload = as_json_dict(as_json_dict(result.structured_content)["result"])
    assert payload["status"] == "stale"
    assert payload["result_available"] is True
    assert payload["evidence_currentness"] == "unchecked_source"
