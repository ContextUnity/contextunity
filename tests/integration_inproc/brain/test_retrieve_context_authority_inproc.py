"""Authority, gate, and isolation contracts of ``BrainService.RetrieveContext`` over gRPC."""

from __future__ import annotations

import grpc
import pytest
from contextunity.brain.service.interceptors import RPC_PERMISSION_MAP
from contextunity.core import ContextUnit, SearchScope, contextunit_pb2
from contextunity.core.permissions import Permissions

from services.brain.tests.engram_evidence_test_support import advance_source_cell, source_cell
from tests.integration_inproc.brain.retrieve_context_support import (
    context_request,
    curate_parent,
    retrieval_harness,
    retrieve,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


async def test_retrieve_context_rejects_missing_read_token_and_malformed_payload() -> None:
    """Guarantee: signed ``brain:read`` is required and malformed inputs fail closed.

    Sensitivity: removing RetrieveContext's permission-map entry makes the
    missing-token assertion fail; accepting unknown request fields makes the
    malformed assertion fail.
    """
    malformed = ContextUnit(
        payload={
            "query_text": "x",
            "scope": {"mode": "tenant"},
            "budget": {"max_context_bytes": 1024},
            "extra": True,
        }
    ).to_protobuf(contextunit_pb2)
    async with retrieval_harness() as harness, harness.stub() as stub:
        with pytest.raises(grpc.aio.AioRpcError) as missing:
            await stub.RetrieveContext(contextunit_pb2.ContextUnit())
        assert missing.value.code() is grpc.StatusCode.UNAUTHENTICATED

        reader = harness.token(permissions=(Permissions.BRAIN_READ,))
        with pytest.raises(grpc.aio.AioRpcError) as invalid:
            await stub.RetrieveContext(malformed, metadata=harness.metadata(reader))
        assert invalid.value.code() is grpc.StatusCode.INVALID_ARGUMENT


async def test_retrieve_context_distinguishes_gate_off_from_applied_empty() -> None:
    """Guarantee: policy termination is not ordinary no-evidence.

    Sensitivity: treating an empty applied search as gate-off, or continuing a
    disabled search, changes either the decision or the closed explanation.
    """
    async with retrieval_harness(search_enabled=False) as harness:
        terminal = await retrieve(harness)
    assert terminal.decision == "gate_off"
    assert terminal.items == () and terminal.facts == ()
    assert terminal.explanation.outcome == "degraded"

    async with retrieval_harness() as harness:
        empty = await retrieve(harness)
    assert empty.decision == "applied"
    assert empty.items == () and empty.facts == ()
    assert empty.explanation.outcome == "no_evidence"


async def test_retrieve_context_fails_closed_for_foreign_subject_scope_and_stale_parent() -> None:
    """Guarantee: a caller never receives a foreign, out-of-scope, or stale parent.

    Sensitivity: omitting subject, exact-scope, or source-currentness checks
    causes the corresponding nonempty-result assertion to fail.
    """
    async with retrieval_harness() as harness:
        source = await source_cell(harness.storage, scope_path="tenant.docs")
        parent = await curate_parent(harness, source.cell_id, markdown="# private parent")
        foreign_result = await retrieve(harness, user_id="other-user")
        outside = await retrieve(harness, context_request(scope=SearchScope(mode="exact", path="outside.docs")))

        foreign_source = await source_cell(
            harness.storage, tenant_id="tenant-b", user_id="user-b", scope_path="tenant.docs"
        )
        foreign_parent = await curate_parent(
            harness, foreign_source.cell_id, markdown="# tenant-b parent", tenant_id="tenant-b", user_id="user-b"
        )
        cross_tenant = await retrieve(harness)
        await advance_source_cell(harness.storage, source)
        stale = await retrieve(harness)

    assert all(item.engram_id != parent.engram_id for item in foreign_result.items)
    assert all(item.engram_id != parent.engram_id for item in outside.items)
    assert all(item.engram_id != foreign_parent.engram_id for item in cross_tenant.items)
    assert all(item.engram_id != parent.engram_id for item in stale.items)


async def test_retrieve_context_permission_map_sensitivity_denies_read_token_before_handler(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guarantee: interceptor permission-map protects RetrieveContext before dispatch.

    Sensitivity is a test-local incompatible permission mapping.  The normal
    ``brain:read`` token must become denied; pytest restores global map state.
    """
    monkeypatch.setitem(RPC_PERMISSION_MAP, "RetrieveContext", Permissions.BRAIN_WRITE)
    async with retrieval_harness() as harness:
        with pytest.raises(Exception, match="PERMISSION_DENIED"):
            await retrieve(harness)
