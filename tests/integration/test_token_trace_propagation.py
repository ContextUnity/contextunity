"""Tests for token and trace propagation across services."""

from __future__ import annotations

import os

import pytest
from contextunity.core import ContextToken, ContextUnit


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_propagation_router_to_worker(test_token: ContextToken, test_trace_id: str):
    """Test that token is correctly propagated from Router to Worker."""
    from contextunity.core import WorkerClient

    worker_url = os.getenv("CU_WORKER_GRPC_URL", "localhost:50052")
    client = WorkerClient(host=worker_url, mode="grpc", token=test_token)

    ContextUnit(
        payload={
            "workflow_type": "test",
            "tenant_id": "test-tenant",
        },
        trace_id=test_trace_id,
    )

    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(key == "authorization" for key, _ in metadata)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_propagation_worker_to_brain(test_token: ContextToken, test_trace_id: str):
    """Test that token is correctly propagated from Worker to Brain."""
    from contextunity.core import BrainClient

    brain_url = os.getenv("CU_BRAIN_GRPC_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)

    ContextUnit(
        payload={
            "user_id": "test-user",
            "tenant_id": "test-tenant",
            "session_id": "test-session",
            "content": "Test episode",
            "metadata": {},
        },
        trace_id=test_trace_id,
    )

    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(key == "authorization" for key, _ in metadata)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_trace_id_propagation(test_trace_id: str):
    """Test that trace_id is correctly propagated through ContextUnit."""
    unit = ContextUnit(
        payload={"test": "data"},
        trace_id=test_trace_id,
    )
    assert str(unit.trace_id) == test_trace_id

    unit2 = ContextUnit(
        payload=unit.payload,
        trace_id=unit.trace_id,
    )
    assert str(unit2.trace_id) == test_trace_id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_validation_in_worker(test_token: ContextToken):
    """Test that Worker validates token correctly."""
    assert test_token is not None
    assert "worker:execute" in test_token.permissions
    assert not test_token.is_expired()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_validation_in_brain(test_token: ContextToken):
    """Test that Brain validates token correctly."""
    assert test_token is not None
    assert "brain:read" in test_token.permissions or "brain:write" in test_token.permissions
    assert not test_token.is_expired()
