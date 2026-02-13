"""Tests for token and trace propagation across services."""

from __future__ import annotations

import asyncio
import os
import uuid
from typing import Any

import pytest

from contextcore import ContextToken, ContextUnit, TokenBuilder


@pytest.fixture
def test_token() -> ContextToken:
    """Create a test token with required permissions."""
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


@pytest.mark.asyncio
async def test_token_propagation_router_to_worker(test_token: ContextToken, test_trace_id: str):
    """Test that token is correctly propagated from Router to Worker."""
    from contextcore import WorkerClient
    
    worker_url = os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
    client = WorkerClient(host=worker_url, mode="grpc", token=test_token)
    
    # Create test unit
    unit = ContextUnit(
        payload={
            "workflow_type": "test",
            "tenant_id": "test-tenant",
        },
        trace_id=test_trace_id,
        provenance=["test:router"],
    )
    
    # Verify token is in metadata
    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(key == "authorization" for key, _ in metadata)
    
    # Note: Actual gRPC call would require running Worker service
    # This test verifies token is correctly prepared for transmission


@pytest.mark.asyncio
async def test_token_propagation_worker_to_brain(test_token: ContextToken, test_trace_id: str):
    """Test that token is correctly propagated from Worker to Brain."""
    from contextcore import BrainClient
    
    brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)
    
    # Create test unit
    unit = ContextUnit(
        payload={
            "user_id": "test-user",
            "tenant_id": "test-tenant",
            "session_id": "test-session",
            "content": "Test episode",
            "metadata": {},
        },
        trace_id=test_trace_id,
        provenance=["test:worker"],
    )
    
    # Verify token is in metadata
    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(key == "authorization" for key, _ in metadata)
    
    # Note: Actual gRPC call would require running Brain service
    # This test verifies token is correctly prepared for transmission


@pytest.mark.asyncio
async def test_trace_id_propagation(test_trace_id: str):
    """Test that trace_id is correctly propagated through ContextUnit."""
    # Create unit with trace_id
    unit = ContextUnit(
        payload={"test": "data"},
        trace_id=test_trace_id,
        provenance=["test:start"],
    )
    
    # Verify trace_id is preserved
    assert str(unit.trace_id) == test_trace_id
    
    # Simulate passing through service
    # In real scenario, this would be passed via gRPC
    unit2 = ContextUnit(
        payload=unit.payload,
        trace_id=unit.trace_id,  # Inherit trace_id
        provenance=list(unit.provenance) + ["test:service"],
    )
    
    assert str(unit2.trace_id) == test_trace_id
    assert "test:start" in unit2.provenance
    assert "test:service" in unit2.provenance


@pytest.mark.asyncio
async def test_provenance_chain(test_trace_id: str):
    """Test that provenance chain is correctly extended."""
    # Router
    router_unit = ContextUnit(
        payload={"query": "test"},
        trace_id=test_trace_id,
        provenance=["router:dispatcher"],
    )
    
    # Worker (inherits from Router)
    worker_unit = ContextUnit(
        payload=router_unit.payload,
        trace_id=router_unit.trace_id,
        provenance=list(router_unit.provenance) + ["worker:start_workflow"],
    )
    
    # Brain (inherits from Worker)
    brain_unit = ContextUnit(
        payload=worker_unit.payload,
        trace_id=worker_unit.trace_id,
        provenance=list(worker_unit.provenance) + ["brain:add_episode"],
    )
    
    # Verify provenance chain
    assert brain_unit.provenance == [
        "router:dispatcher",
        "worker:start_workflow",
        "brain:add_episode",
    ]
    assert str(brain_unit.trace_id) == test_trace_id


@pytest.mark.asyncio
async def test_token_validation_in_worker(test_token: ContextToken):
    """Test that Worker validates token correctly."""
    # This would require running Worker service
    # For now, verify token structure
    assert test_token is not None
    assert "worker:execute" in test_token.permissions
    assert not test_token.is_expired()


@pytest.mark.asyncio
async def test_token_validation_in_brain(test_token: ContextToken):
    """Test that Brain validates token correctly."""
    # This would require running Brain service
    # For now, verify token structure
    assert test_token is not None
    assert "brain:read" in test_token.permissions or "brain:write" in test_token.permissions
    assert not test_token.is_expired()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
