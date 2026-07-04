"""Shared fixtures for contract smoke tests (no live services)."""

from __future__ import annotations

import uuid

import pytest
from contextunity.core import ContextToken, TokenBuilder


@pytest.fixture(autouse=True)
def auth_env(monkeypatch):
    """Open-source auth: HMAC backend + project identity for signed metadata.

    ``set_project_identity``/``set_signing_backend`` mutate process-global
    singletons that ``monkeypatch`` cannot undo. Without an explicit reset on
    teardown, this "test-project"/"test-secret-1234" state leaks into
    whatever test runs next in the same process — the same bug class fixed
    in ``tests/integration_inproc/conftest.py``'s ``inproc_auth_env`` (see
    ``planner/roadmap/phase-01/tasks/brain-sdk-blackboard-parity.md``), found
    a second time here during CP-1b (2026-07-04): this fixture had zero
    teardown at all, not even a partial one.
    """
    from contextunity.core.config import get_core_config, reset_core_config
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity
    from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend

    reset_core_config()
    monkeypatch.setenv("CU_PROJECT_SECRET", "test-secret-1234")

    config = get_core_config()
    monkeypatch.setattr(config.security, "project_secret", "test-secret-1234")
    monkeypatch.setattr(config, "shield_url", "")

    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))
    try:
        yield
    finally:
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()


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
