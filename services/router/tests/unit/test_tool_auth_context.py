"""Tests for resolve_tool_context_token (Brain tools fail-closed)."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

import pytest
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.tools.auth_context import resolve_tool_context_token


@contextmanager
def _resolver_sources(
    *, auth_token: ContextToken | None, graph_token: ContextToken | None
) -> Generator[None, None, None]:
    reset_auth_context()
    graph_token_ref = None
    if auth_token is not None:
        set_auth_context(
            VerifiedAuthContext.from_token(auth_token, token_string="serialized-grpc-token")
        )
    if graph_token is not None:
        graph_token_ref = set_current_access_token(graph_token)
    try:
        yield
    finally:
        reset_auth_context()
        if graph_token_ref is not None:
            reset_current_access_token(graph_token_ref)


class TestResolveToolContextToken:
    def test_prefers_auth_context_token_when_both_sources_are_present(self) -> None:
        grpc_token = ContextToken(token_id="grpc-token", permissions=("brain:read",))
        graph_token = ContextToken(token_id="graph-token", permissions=("brain:write",))

        with _resolver_sources(auth_token=grpc_token, graph_token=graph_token):
            assert resolve_tool_context_token() is grpc_token

    def test_falls_back_to_graph_contextvar_when_auth_context_is_unset(self) -> None:
        graph_token = ContextToken(token_id="graph-token", permissions=("brain:read",))

        with _resolver_sources(auth_token=None, graph_token=graph_token):
            assert resolve_tool_context_token() is graph_token

    def test_fail_closed_without_any_scoped_token(self) -> None:
        with _resolver_sources(auth_token=None, graph_token=None):
            with pytest.raises(SecurityError, match="Brain tool requires"):
                resolve_tool_context_token()


pytestmark = pytest.mark.ordinary
