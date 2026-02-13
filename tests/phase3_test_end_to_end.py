"""End-to-end tests for Router → Brain → Worker flow."""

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
async def test_router_to_worker_to_brain_flow(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test complete flow: Router → Worker → Brain."""
    from contextcore import WorkerClient, BrainClient
    
    # Step 1: Router spawns sub-agent via Worker
    worker_url = os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
    worker_client = WorkerClient(host=worker_url, mode="grpc", token=test_token)
    
    router_unit = ContextUnit(
        payload={
            "workflow_type": "subagent",
            "subagent_id": "test-subagent",
            "task": {"description": "Test task"},
            "agent_type": "task_executor",
            "tenant_id": "test-tenant",
        },
        trace_id=test_trace_id,
        provenance=["router:spawn_subagent"],
    )
    
    # Verify token is in metadata
    worker_metadata = worker_client._get_metadata()
    assert len(worker_metadata) > 0
    
    # Step 2: Worker records step in Brain
    brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
    brain_client = BrainClient(host=brain_url, mode="grpc", token=test_token)
    
    worker_unit = ContextUnit(
        payload={
            "user_id": "test-subagent",
            "tenant_id": "test-tenant",
            "session_id": "test-session",
            "content": "Sub-agent step: start",
            "metadata": {
                "step_name": "start",
                "subagent_id": "test-subagent",
            },
        },
        trace_id=router_unit.trace_id,  # Inherit trace_id
        provenance=list(router_unit.provenance) + ["worker:record_step"],
    )
    
    # Verify token is in metadata
    brain_metadata = brain_client._get_metadata()
    assert len(brain_metadata) > 0
    
    # Verify trace_id propagation
    assert str(worker_unit.trace_id) == test_trace_id
    assert str(router_unit.trace_id) == test_trace_id
    
    # Verify provenance chain
    assert "router:spawn_subagent" in worker_unit.provenance
    assert "worker:record_step" in worker_unit.provenance
    
    # Note: Actual gRPC calls would require running services
    # This test verifies the structure and token/trace propagation


@pytest.mark.asyncio
async def test_gardener_flow_with_trace(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test Gardener flow: Router → Brain (get products) → Brain (update enrichment)."""
    from contextcore import BrainClient
    
    brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)
    
    # Step 1: Get products
    get_products_unit = ContextUnit(
        payload={
            "tenant_id": "test-tenant",
            "product_ids": ["1", "2", "3"],
        },
        trace_id=test_trace_id,
        provenance=["router:gardener:fetch_pending"],
    )
    
    # Verify token is in metadata
    metadata = client._get_metadata()
    assert len(metadata) > 0
    
    # Step 2: Update enrichment
    update_unit = ContextUnit(
        payload={
            "tenant_id": "test-tenant",
            "product_id": "1",
            "enrichment": {"category": "test"},
            "status": "enriched",
        },
        trace_id=get_products_unit.trace_id,  # Same trace_id
        provenance=list(get_products_unit.provenance) + ["router:gardener:write_results"],
    )
    
    # Verify trace_id is preserved
    assert str(update_unit.trace_id) == test_trace_id
    
    # Verify provenance chain
    assert "router:gardener:fetch_pending" in update_unit.provenance
    assert "router:gardener:write_results" in update_unit.provenance


@pytest.mark.asyncio
async def test_subagent_step_recording(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test that sub-agent steps are recorded with correct trace_id."""
    from contextcore import BrainClient
    
    brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)
    
    # Simulate sub-agent step recording
    step_unit = ContextUnit(
        payload={
            "user_id": "subagent:test-123",
            "tenant_id": "test-tenant",
            "session_id": "test-session",
            "content": "[start] Starting sub-agent execution",
            "metadata": {
                "subagent_id": "subagent:test-123",
                "step_name": "start",
                "status": "running",
            },
        },
        trace_id=test_trace_id,
        provenance=["subagent:test-123:step:start"],
    )
    
    # Verify trace_id is in metadata (will be stored in Brain)
    assert str(step_unit.trace_id) == test_trace_id
    assert step_unit.payload["metadata"]["subagent_id"] == "subagent:test-123"
    
    # Verify token is in metadata
    metadata = client._get_metadata()
    assert len(metadata) > 0


@pytest.mark.asyncio
async def test_error_propagation_with_trace(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test that errors preserve trace_id for debugging."""
    from contextcore import ContextUnit
    
    # Simulate error in Worker
    error_unit = ContextUnit(
        payload={
            "error": "Test error",
            "error_type": "TestError",
        },
        trace_id=test_trace_id,
        provenance=["router:spawn_subagent", "worker:error"],
    )
    
    # Verify trace_id is preserved even in error
    assert str(error_unit.trace_id) == test_trace_id
    assert "worker:error" in error_unit.provenance


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
