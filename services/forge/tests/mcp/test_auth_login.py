"""Forge MCP bearer must not open a browser dashboard session."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from test_forge_auth_login import (
    client as client,
)
from test_forge_auth_login import (
    reset_forge_config as reset_forge_config,
)
from test_forge_auth_login import (
    test_mcp_case_bearer_never_authenticates_dashboard as _mcp_bearer_case,
)


def test_mcp_bearer_never_authenticates_dashboard(
    monkeypatch: pytest.MonkeyPatch,
    client: TestClient,
) -> None:
    _mcp_bearer_case(monkeypatch, client)
