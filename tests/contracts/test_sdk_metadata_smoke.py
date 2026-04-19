"""Contract smoke: SDK metadata and ContextUnit invariants (no gRPC I/O)."""

from __future__ import annotations

import os

import pytest
from contextunity.core import ContextToken, ContextUnit

pytestmark = pytest.mark.contract


@pytest.mark.asyncio
async def test_worker_client_metadata_non_empty(test_token: ContextToken, test_trace_id: str):
    from contextunity.core import WorkerClient

    worker_url = os.getenv("CU_WORKER_GRPC_URL", "localhost:50052")
    client = WorkerClient(host=worker_url, token=test_token)
    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(k == "authorization" for k, _ in metadata)

    unit = ContextUnit(
        payload={"workflow_type": "test", "tenant_id": "test-tenant"},
        trace_id=test_trace_id,
    )
    assert str(unit.trace_id) == test_trace_id


@pytest.mark.asyncio
async def test_brain_client_metadata_non_empty(test_token: ContextToken, test_trace_id: str):
    from contextunity.core import BrainClient

    brain_url = os.getenv("CU_BRAIN_GRPC_URL", "localhost:50051")
    client = BrainClient(host=brain_url, mode="grpc", token=test_token)
    metadata = client._get_metadata()
    assert len(metadata) > 0
    assert any(k == "authorization" for k, _ in metadata)

    unit = ContextUnit(
        payload={
            "user_id": "u1",
            "tenant_id": "test-tenant",
            "session_id": "s1",
            "content": "episode",
            "metadata": {},
        },
        trace_id=test_trace_id,
    )
    assert str(unit.trace_id) == test_trace_id


def test_trace_id_roundtrip_on_context_unit(test_trace_id: str):
    unit = ContextUnit(payload={"test": "data"}, trace_id=test_trace_id)
    assert str(unit.trace_id) == test_trace_id
    unit2 = ContextUnit(payload=unit.payload, trace_id=unit.trace_id)
    assert str(unit2.trace_id) == test_trace_id


def test_token_fixture_has_expected_permissions(test_token: ContextToken):
    assert test_token is not None
    assert "worker:execute" in test_token.permissions
    assert "brain:read" in test_token.permissions or "brain:write" in test_token.permissions
    assert not test_token.is_expired()
