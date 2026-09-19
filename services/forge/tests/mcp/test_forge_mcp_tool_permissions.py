"""Permission registry tests for the remote Forge MCP catalog."""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.forge.auth import mcp as mcp_auth

READ_TOOLS = frozenset({"get_doc_job_status"})
WRITE_TOOLS = frozenset({"enqueue_doc_delete", "enqueue_doc_refresh", "enqueue_doc_rename"})
EDGE_READ_TOOLS = frozenset({"traverse_cell_graph"})
ENGRAM_READ_TOOLS = frozenset({"get_engram_view", "focus_engram_view", "expand_engram_view"})
MEMORY_READ_TOOLS = frozenset({"search_cells", "retrieve_context_explanation"})
CONSOLIDATION_READ_TOOLS = frozenset({"get_consolidation_run", "explain_consolidation_run"})


def _tok(*permissions: str) -> ContextToken:
    return ContextToken(token_id="t", permissions=permissions)


def _read_token(_bearer: str | None) -> ContextToken:
    return _tok(Permissions.ADMIN_READ)


def _write_token(_bearer: str | None) -> ContextToken:
    return _tok(Permissions.ADMIN_READ, Permissions.ADMIN_WRITE)


def _brain_token(_bearer: str | None) -> ContextToken:
    return _tok(Permissions.BRAIN_READ)


def test_http_permission_registry_exactly_matches_active_remote_tools() -> None:
    assert mcp_auth.HTTP_TOOL_PERMISSIONS == {
        "get_doc_job_status": Permissions.ADMIN_READ,
        "enqueue_doc_delete": Permissions.ADMIN_WRITE,
        "enqueue_doc_refresh": Permissions.ADMIN_WRITE,
        "enqueue_doc_rename": Permissions.ADMIN_WRITE,
        "search_cells": Permissions.BRAIN_READ,
        "retrieve_context_explanation": Permissions.BRAIN_READ,
        "start_consolidation": Permissions.BRAIN_WRITE,
        "get_consolidation_run": Permissions.BRAIN_READ,
        "explain_consolidation_run": Permissions.BRAIN_READ,
        "traverse_cell_graph": Permissions.BRAIN_READ,
        "get_engram_view": Permissions.BRAIN_READ,
        "focus_engram_view": Permissions.BRAIN_READ,
        "expand_engram_view": Permissions.BRAIN_READ,
    }


@pytest.mark.parametrize("tool_name", READ_TOOLS)
def test_read_token_is_limited_to_declared_read_tools(
    monkeypatch: pytest.MonkeyPatch, tool_name: str
) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _read_token)

    assert mcp_auth.check_mcp_tool_access("token", tool_name) == (True, "")
    for denied_tool in (
        WRITE_TOOLS
        | EDGE_READ_TOOLS
        | ENGRAM_READ_TOOLS
        | MEMORY_READ_TOOLS
        | CONSOLIDATION_READ_TOOLS
        | {"start_consolidation"}
    ):
        assert not mcp_auth.check_mcp_tool_access("token", denied_tool)[0]


@pytest.mark.parametrize("tool_name", WRITE_TOOLS)
def test_write_token_allows_declared_write_tools(
    monkeypatch: pytest.MonkeyPatch, tool_name: str
) -> None:
    monkeypatch.setattr(
        mcp_auth,
        "verify_mcp_bearer",
        _write_token,
    )

    assert mcp_auth.check_mcp_tool_access("token", tool_name) == (True, "")


@pytest.mark.parametrize(
    "tool_name",
    EDGE_READ_TOOLS | MEMORY_READ_TOOLS | ENGRAM_READ_TOOLS | CONSOLIDATION_READ_TOOLS,
)
def test_memory_read_requires_brain_read_permission(
    monkeypatch: pytest.MonkeyPatch,
    tool_name: str,
) -> None:
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _read_token)

    allowed, reason = mcp_auth.check_mcp_tool_access("token", tool_name)

    assert not allowed
    assert Permissions.BRAIN_READ in reason
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _brain_token)
    assert mcp_auth.check_mcp_tool_access("token", tool_name) == (True, "")


def test_engram_resource_requires_brain_read_permission(monkeypatch: pytest.MonkeyPatch) -> None:
    uri = "engram://view/11111111-1111-1111-1111-111111111111/1/" + "a" * 64 + "/" + "b" * 64
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _read_token)

    allowed, reason = mcp_auth.check_mcp_resource_access("token", uri)

    assert not allowed
    assert Permissions.BRAIN_READ in reason
    monkeypatch.setattr(mcp_auth, "verify_mcp_bearer", _brain_token)
    assert mcp_auth.check_mcp_resource_access("token", uri) == (True, "")
