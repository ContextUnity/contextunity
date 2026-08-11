"""Observer -> Brain Trace/UDB through the real in-process gRPC boundary."""

from __future__ import annotations

from uuid import uuid4

import pytest
from contextunity.core import ContextToken
from contextunity.core.sdk import BrainClient
from contextunity.core.types import JsonDict
from contextunity.core.udb import DebugCaseQuery
from contextunity.worker.jobs.memory_synthesis_contracts import MemorySynthesisResult
from contextunity.worker.jobs.memory_synthesis_observer import MemorySynthesisObserver

pytestmark = pytest.mark.inproc


class RejectDlq:
    """Prove the healthy authoritative path does not require DLQ-0."""

    async def write(self, event: JsonDict) -> None:
        _ = event
        raise AssertionError("healthy Trace/UDB delivery must not write DLQ-0")


def _token(token_builder, tenant_id: str) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=("brain:read", "trace:read", "trace:write"),
        allowed_tenants=(tenant_id,),
        ttl_s=3600.0,
    )


@pytest.mark.asyncio
async def test_failed_synthesis_observer_round_trips_trace_and_udb(
    brain_grpc_addr: str,
    token_builder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextunity.brain.core.config import get_core_config

    monkeypatch.setattr(get_core_config().udb, "enabled", True)
    tenant_id = "test-project"
    run_id = uuid4()
    client = BrainClient(host=brain_grpc_addr, token=_token(token_builder, tenant_id))
    observer = MemorySynthesisObserver(
        tenant_id=tenant_id,
        project_id=tenant_id,
        run_id=run_id,
        client=client,
        udb_enabled=True,
        max_attempts=2,
        max_steps=16,
    )
    observer.record_step("memory-synthesis.embedding-preflight")
    observer.record_step(
        "memory-synthesis.conversation-history-query",
        status="failed",
        error_code="memory_synthesis.query_conversation_history_failed",
    )

    try:
        result = await observer.finalize(
            MemorySynthesisResult(
                status="failed",
                tenant_id=tenant_id,
                run_id=str(run_id),
                reason="brain_unavailable",
                dlq_events=1,
            ),
            writer=RejectDlq(),
        )
        traces = await client.get_traces(tenant_id=tenant_id, limit=10)
        cases = await client.query_debug_cases(DebugCaseQuery(limit=10))
    finally:
        await client.close()

    assert result.evidence is not None
    assert result.evidence.trace_outcome == "created"
    assert result.evidence.fault_occurrence_id is not None
    matching = [trace for trace in traces if trace["id"] == str(result.evidence.run.trace_id)]
    assert len(matching) == 1
    trace = matching[0]
    assert trace["graph_run_id"] == str(run_id)
    assert trace["terminal_status"] == "failed"
    assert trace["terminal_reason"] == "failed"
    assert trace["trace_schema_version"] == "contextunity.execution-trace/v3"
    assert [step["name"] for step in trace["steps"]] == [
        "memory-synthesis.run-started",
        "memory-synthesis.embedding-preflight",
        "memory-synthesis.conversation-history-query",
    ]
    assert len(cases) == 1
    assert cases[0].operation_kind == "memory_synthesis"
    assert cases[0].fault_count == 1
