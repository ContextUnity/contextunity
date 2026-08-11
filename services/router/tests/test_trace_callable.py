"""Regression coverage for removed legacy trace callables and auth context."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken

from contextunity.router.modules.tools import (
    brain_trace_tools,
    discover_all_tools,
    discover_tools_for_project,
)
from contextunity.router.modules.tools.auth_context import resolve_tool_context_token


def test_legacy_trace_callable_is_absent_from_module_and_discovery() -> None:
    assert not hasattr(brain_trace_tools, "log_execution_trace")
    assert "log_execution_trace" not in brain_trace_tools.__all__
    assert "log_execution_trace" not in {tool.name for tool in discover_all_tools()}
    assert "log_execution_trace" not in {
        tool.name for tool in discover_tools_for_project("project-a")
    }


def test_resolve_tool_context_token_success() -> None:
    token = ContextToken(token_id="trace-test", permissions=("brain:write",))
    with patch(
        "contextunity.core.authz.context.get_auth_context",
        return_value=SimpleNamespace(token=token),
    ):
        assert resolve_tool_context_token() is token


def test_resolve_tool_context_token_fails_closed() -> None:
    with patch("contextunity.core.authz.context.get_auth_context", return_value=None):
        with patch("contextunity.router.core.context.get_current_access_token", return_value=None):
            with pytest.raises(SecurityError):
                resolve_tool_context_token()
