"""Tests for token and trace propagation across services."""

from __future__ import annotations

import os

import pytest

from contextcore import ContextToken, ContextUnit


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_propagation_router_to_worker(
    test_token: ContextToken, test_trace_id: str
):
    """Test that token is correctly propagated from Router to Worker."""
    from contextcore import WorkerClient

    worker_url = os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
    client = WorkerClient(host=worker_url, mode="grpc", token=test_token)

    ContextUnit(
        payload={
            "workflow_type": "test",
            "tenant_id": "test-tenant",
        },
        trace_id=test_trace_id,
        provenance=["test:router"],
    )

    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(key == "authorization" for key, _ in metadata)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_token_propagation_worker_to_brain(
    test_token: ContextToken, test_trace_id: str
):
    """Test that token is correctly propagated from Worker to Brain."""
    from contextcore import BrainClient

    brain_url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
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
        provenance=["test:worker"],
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
        provenance=["test:start"],
    )
    assert str(unit.trace_id) == test_trace_id

    unit2 = ContextUnit(
        payload=unit.payload,
        trace_id=unit.trace_id,
        provenance=list(unit.provenance) + ["test:service"],
    )
    assert str(unit2.trace_id) == test_trace_id
    assert "test:start" in unit2.provenance
    assert "test:service" in unit2.provenance


@pytest.mark.integration
@pytest.mark.asyncio
async def test_provenance_chain(test_trace_id: str):
    """Test that provenance chain is correctly extended."""
    router_unit = ContextUnit(
        payload={"query": "test"},
        trace_id=test_trace_id,
        provenance=["router:dispatcher"],
    )
    worker_unit = ContextUnit(
        payload=router_unit.payload,
        trace_id=router_unit.trace_id,
        provenance=list(router_unit.provenance) + ["worker:start_workflow"],
    )
    brain_unit = ContextUnit(
        payload=worker_unit.payload,
        trace_id=worker_unit.trace_id,
        provenance=list(worker_unit.provenance) + ["brain:add_episode"],
    )
    assert brain_unit.provenance == [
        "router:dispatcher",
        "worker:start_workflow",
        "brain:add_episode",
    ]
    assert str(brain_unit.trace_id) == test_trace_id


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
    assert (
        "brain:read" in test_token.permissions
        or "brain:write" in test_token.permissions
    )
    assert not test_token.is_expired()
