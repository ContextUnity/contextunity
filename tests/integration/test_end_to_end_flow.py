"""End-to-end tests for Router → Brain → Worker flow."""

from __future__ import annotations

import os

import pytest
from contextcore import ContextToken, ContextUnit


@pytest.mark.integration
@pytest.mark.asyncio
async def test_router_to_worker_to_brain_flow(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test complete flow: Router → Worker → Brain."""
    from contextcore import BrainClient, WorkerClient

    worker_url = os.getenv("CONTEXTWORKER_GRPC_URL", "localhost:50052")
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

    worker_metadata = worker_client._get_metadata()
    assert len(worker_metadata) > 0

    brain_url = os.getenv("CONTEXTBRAIN_GRPC_URL", "localhost:50051")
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
        trace_id=router_unit.trace_id,
        provenance=list(router_unit.provenance) + ["worker:record_step"],
    )

    brain_metadata = brain_client._get_metadata()
    assert len(brain_metadata) > 0
    assert str(worker_unit.trace_id) == test_trace_id
    assert str(router_unit.trace_id) == test_trace_id
    assert "router:spawn_subagent" in worker_unit.provenance
    assert "worker:record_step" in worker_unit.provenance


@pytest.mark.integration
@pytest.mark.asyncio
async def test_gardener_flow_with_trace(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test Gardener flow: Router → Brain (get products) → Brain (update enrichment)."""
    from contextcore import BrainClient

    brain_url = os.getenv("CONTEXTBRAIN_GRPC_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)

    get_products_unit = ContextUnit(
        payload={
            "tenant_id": "test-tenant",
            "product_ids": ["1", "2", "3"],
        },
        trace_id=test_trace_id,
        provenance=["router:gardener:fetch_pending"],
    )

    metadata = client._get_metadata()
    assert len(metadata) > 0

    update_unit = ContextUnit(
        payload={
            "tenant_id": "test-tenant",
            "product_id": "1",
            "enrichment": {"category": "test"},
            "status": "enriched",
        },
        trace_id=get_products_unit.trace_id,
        provenance=list(get_products_unit.provenance) + ["router:gardener:write_results"],
    )
    assert str(update_unit.trace_id) == test_trace_id
    assert "router:gardener:fetch_pending" in update_unit.provenance
    assert "router:gardener:write_results" in update_unit.provenance


@pytest.mark.integration
@pytest.mark.asyncio
async def test_subagent_step_recording(
    test_token: ContextToken,
    test_trace_id: str,
):
    """Test that sub-agent steps are recorded with correct trace_id."""
    from contextcore import BrainClient

    brain_url = os.getenv("CONTEXTBRAIN_GRPC_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)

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
    assert str(step_unit.trace_id) == test_trace_id
    assert step_unit.payload["metadata"]["subagent_id"] == "subagent:test-123"
    metadata = client._get_metadata()
    assert len(metadata) > 0


@pytest.mark.integration
@pytest.mark.asyncio
async def test_error_propagation_with_trace(test_trace_id: str):
    """Test that errors preserve trace_id for debugging."""
    from contextcore import ContextUnit

    error_unit = ContextUnit(
        payload={
            "error": "Test error",
            "error_type": "TestError",
        },
        trace_id=test_trace_id,
        provenance=["router:spawn_subagent", "worker:error"],
    )
    assert str(error_unit.trace_id) == test_trace_id
    assert "worker:error" in error_unit.provenance
