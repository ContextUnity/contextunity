"""Shared fixtures for contract smoke tests (no live services)."""

from __future__ import annotations

import uuid

import pytest
from contextunity.core import ContextToken, TokenBuilder


@pytest.fixture(autouse=True)
def auth_env(monkeypatch):
    """Open-source auth: HMAC backend + project identity for signed metadata."""
    from contextunity.core import config as core_config_module
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk.identity import set_project_identity
    from contextunity.core.signing import HmacBackend, set_signing_backend

    monkeypatch.setattr(core_config_module, "_core_config", None)
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-1234")

    config = get_core_config()
    monkeypatch.setattr(config.security, "project_secret", "test-secret-1234")
    monkeypatch.setattr(config, "shield_url", "")

    set_project_identity(project_id="test-project", tenant_id="test-project")
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))


@pytest.fixture
def test_token() -> ContextToken:
    """Token with common dev scopes (metadata + permission strings only)."""
    builder = TokenBuilder()
    return builder.mint_root(
        user_ctx={},
        permissions=(
            "worker:execute",
            "worker:read",
            "brain:read",
            "brain:write",
        ),
        ttl_s=3600.0,
    )


@pytest.fixture
def test_trace_id() -> str:
    return str(uuid.uuid4())
