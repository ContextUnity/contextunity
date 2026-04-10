"""Shared fixtures for cross-service integration tests."""

from __future__ import annotations

import uuid

import pytest
from contextunity.core import ContextToken, TokenBuilder


@pytest.fixture(autouse=True)
def auth_env(monkeypatch):
    """Set default Open Source auth environment for integration tests.
    Also initializes the global signing backend so clients can pick it up.
    """
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk.identity import set_project_identity
    from contextunity.core.signing import HmacBackend, set_signing_backend

    config = get_core_config()
    monkeypatch.setattr(config.security, "project_secret", "test-secret-1234")
    monkeypatch.setattr(config, "shield_url", "")
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-1234")

    # Set project identity (normally set by bootstrap from manifest)
    set_project_identity(project_id="test-project", tenant_id="test-project")

    # Set up global backend for clients created in tests
    backend = HmacBackend("test-project", "test-secret-1234")
    set_signing_backend(backend)


@pytest.fixture
def test_token() -> ContextToken:
    """Create a test token with permissions for worker and brain."""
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
    """Generate a test trace ID."""
    return str(uuid.uuid4())
