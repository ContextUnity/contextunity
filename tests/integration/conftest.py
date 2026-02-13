"""Shared fixtures for cross-service integration tests."""

from __future__ import annotations

import uuid

import pytest

from contextcore import ContextToken, TokenBuilder


@pytest.fixture
def test_token() -> ContextToken:
    """Create a test token with permissions for worker and brain."""
    builder = TokenBuilder(enabled=True)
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
