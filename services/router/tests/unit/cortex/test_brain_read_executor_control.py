"""Production executor integration for concrete degradation and Trace evidence."""

from __future__ import annotations

import asyncio
from time import perf_counter
from uuid import UUID

import pytest
from contextunity.core.exceptions import ScopePolicyError
from contextunity.core.sdk.models import CellSearchResultSet
from contextunity.core.tokens import ContextToken

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.brain_reads import (
    BrainReadDeadlineExceededError,
    BrainReadEvidenceUnavailableError,
    BrainReadQueueFullError,
)
from contextunity.router.cortex.compiler.platform_tools.brain import (
    executors,
    read_common,
    read_memory,
    read_search,
    read_synapse,
)
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainMemoryReadConfig,
    BrainSearchConfig,
    BrainSynapseQueryConfig,
)
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    ExecutionIdentity,
    FaultRef,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder


class CancellableBrainClient:
    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.release = asyncio.Event()
        self.cancelled = asyncio.Event()

    async def search_cells_with_policy(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int,
        source_types=None,
        user_id: str | None = None,
        scope_path: str | None = None,
        scope_match: str | None = None,
        max_depth: int | None = None,
    ) -> CellSearchResultSet:
        self.entered.set()
        try:
            await self.release.wait()
        except asyncio.CancelledError:
            self.cancelled.set()
            raise
        return CellSearchResultSet(
            scope_policy_decision="applied", scope_policy_max_depth=max_depth
        )


class ControlledBrainClient:
    def __init__(self) -> None:
        self.search_limits: list[int] = []
        self.fact_limits: list[int] = []
        self.history_limits: list[int] = []
        self.synapse_limits: list[int] = []

    async def search_cells_with_policy(
        self,
        *,
        tenant_id: str,
        query_text: str,
        limit: int,
        source_types=None,
        user_id: str | None = None,
        scope_path: str | None = None,
        scope_match: str | None = None,
        max_depth: int | None = None,
    ) -> CellSearchResultSet:
        self.search_limits.append(limit)
        return CellSearchResultSet(
            scope_policy_decision="applied", scope_policy_max_depth=max_depth
        )

    async def query_cells(self, *, tenant_id: str, user_id: str, limit: int, scope_path=None):
        self.fact_limits.append(limit)
        return []

    async def query_conversation_history(
        self, *, tenant_id: str, projection: str, user_id: str, limit: int
    ):
        self.history_limits.append(limit)
        return []

    async def query_synapses(self, **kwargs):
        self.synapse_limits.append(kwargs["limit"])
        return []


def state() -> dict[str, object]:
    token = ContextToken(
        token_id="token-a",
        permissions=("brain:read", "memory:read"),
        allowed_tenants=("acme",),
        user_id="user-a",
        agent_id="agent-a",
    )
    return {
        "__token__": token,
        "tenant_id": "acme",
        "trace_id": "10000000-0000-4000-8000-000000000001",
        "_last_node": "memory-node",
        "dynamic": {"query": "bounded", "brain_read_pressure": 100},
    }


@pytest.fixture()
def controlled_runtime(monkeypatch: pytest.MonkeyPatch):
    config = RouterConfig.model_validate(
        {
            "router": {"tenants": ["acme"]},
            "memory": {
                "udb": {
                    "enabled": True,
                    "fault_spool_enabled": True,
                },
                "brain_reads": {
                    "bulkhead": {"enabled": True},
                    "coalescing": {"enabled": True},
                    "degradation": {"enabled": True},
                },
            },
        }
    )
    set_core_config(config)
    client = ControlledBrainClient()
    for module in (read_memory, read_search, read_synapse):
        monkeypatch.setattr(module, "_get_brain_client", lambda tenant_id, token: client)

    run_id = UUID("20000000-0000-4000-8000-000000000002")
    trace_id = UUID("10000000-0000-4000-8000-000000000001")
    identity = ExecutionIdentity(
        run_id=run_id,
        trace_id=trace_id,
        tenant_id="acme",
        principal_id="agent-a",
        project_id="project-a",
        graph_id="graph-a",
    )
    recorder = InMemoryRunRecorder(
        identity,
        CorrelationContext(run_id=run_id, trace_id=trace_id),
    )
    monkeypatch.setattr(read_common, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(read_common, "get_active_runtime_evidence_identity", lambda: identity)

    async def report(**kwargs):
        return FaultRef(UUID("30000000-0000-4000-8000-000000000003"))

    monkeypatch.setattr(read_common, "report_brain_read_fault_evidence", report)
    yield client, recorder
    reset_core_config()


@pytest.mark.asyncio
async def test_negative_evidence_reporting_fails_typed_when_no_durable_ref(
    monkeypatch: pytest.MonkeyPatch,
    controlled_runtime,
) -> None:
    client, _recorder = controlled_runtime

    async def unavailable_evidence(**kwargs) -> None:
        return None

    async def unavailable_brain(**kwargs):
        raise ConnectionError("brain unavailable")

    monkeypatch.setattr(read_common, "report_brain_read_fault_evidence", unavailable_evidence)
    monkeypatch.setattr(client, "query_cells", unavailable_brain)
    with pytest.raises(BrainReadEvidenceUnavailableError):
        await executors.brain_memory_read_executor(
            state(),
            BrainMemoryReadConfig(search_depth="deep", facts_limit=50, last_n=10),
        )


@pytest.mark.asyncio
async def test_controlled_search_unavailability_requires_durable_evidence(
    monkeypatch: pytest.MonkeyPatch,
    controlled_runtime,
) -> None:
    async def unavailable_search(**kwargs):
        raise ConnectionError("brain unavailable")

    async def unavailable_evidence(**kwargs) -> None:
        return None

    monkeypatch.setattr(read_search, "brain_search_with_udb_recovery", unavailable_search)
    monkeypatch.setattr(read_common, "report_brain_read_fault_evidence", unavailable_evidence)

    with pytest.raises(BrainReadEvidenceUnavailableError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=20))


@pytest.mark.asyncio
async def test_scope_policy_reject_is_traced_without_udb_fault(
    monkeypatch: pytest.MonkeyPatch,
    controlled_runtime,
) -> None:
    _client, recorder = controlled_runtime

    async def policy_reject(**kwargs):
        raise ScopePolicyError(decision="denied")

    monkeypatch.setattr(read_search, "brain_search_with_udb_recovery", policy_reject)

    with pytest.raises(ScopePolicyError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))

    evidence = recorder.control_snapshot().brain_reads[-1]
    assert evidence.outcome == "policy_fault"
    assert evidence.retryable is False
    assert evidence.fault_ref is None
    assert recorder.control_snapshot().fault_refs == ()


@pytest.mark.asyncio
async def test_caller_pressure_cannot_degrade_claimed_executors(
    controlled_runtime,
) -> None:
    client, recorder = controlled_runtime
    search = await executors.brain_search_executor(state(), BrainSearchConfig(top_k=20))
    memory = await executors.brain_memory_read_executor(
        state(),
        BrainMemoryReadConfig(search_depth="deep", facts_limit=50, last_n=10),
    )
    synapses = await executors.brain_synapse_query_executor(
        state(),
        BrainSynapseQueryConfig(limit=20),
    )

    assert client.search_limits == [20]
    assert client.fact_limits == [50]
    assert client.history_limits == [10]
    assert client.synapse_limits == [20]
    assert search["brain_read_effective_depth"] == "deep"
    assert memory["brain_read_effective_depth"] == "deep"
    assert synapses["brain_read_effective_depth"] == "research"
    evidence = recorder.control_snapshot().brain_reads
    assert len(evidence) == 3
    assert {item.query_kind for item in evidence} == {
        "cell_search",
        "memory_read",
        "synapse_query",
    }
    assert all(
        item.outcome == "executed" and not item.degraded and item.fault_ref is None
        for item in evidence
    )


@pytest.mark.asyncio
async def test_queue_full_records_retryable_trace_and_linked_udb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig.model_validate(
        {
            "router": {"tenants": ["acme"]},
            "memory": {
                "udb": {"enabled": True, "fault_spool_enabled": True},
                "brain_reads": {
                    "bulkhead": {
                        "enabled": True,
                        "global_limit": 1,
                        "per_tenant_limit": 1,
                        "max_queue": 1,
                        "per_tenant_queue_limit": 1,
                    }
                },
            },
        }
    )
    set_core_config(config)
    client = CancellableBrainClient()
    for module in (read_memory, read_search, read_synapse):
        monkeypatch.setattr(module, "_get_brain_client", lambda tenant_id, token: client)
    run_id = UUID("20000000-0000-4000-8000-000000000002")
    trace_id = UUID("10000000-0000-4000-8000-000000000001")
    identity = ExecutionIdentity(
        run_id=run_id,
        trace_id=trace_id,
        tenant_id="acme",
        principal_id="agent-a",
        project_id="project-a",
        graph_id="graph-a",
    )
    recorder = InMemoryRunRecorder(identity, CorrelationContext(run_id=run_id, trace_id=trace_id))
    monkeypatch.setattr(read_common, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(read_common, "get_active_runtime_evidence_identity", lambda: identity)

    async def report(**kwargs):
        return FaultRef(UUID("30000000-0000-4000-8000-000000000003"))

    monkeypatch.setattr(read_common, "report_brain_read_fault_evidence", report)
    owner = asyncio.create_task(
        executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    )
    await client.entered.wait()
    queued = asyncio.create_task(
        executors.brain_search_executor(state(), BrainSearchConfig(top_k=6))
    )
    await asyncio.sleep(0)
    with pytest.raises(BrainReadQueueFullError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=7))
    failure = recorder.control_snapshot().brain_reads[-1]
    assert failure.outcome == "queue_full"
    assert failure.retryable is True
    assert failure.fault_ref is not None
    assert recorder.control_snapshot().fault_refs[-1] == failure.fault_ref
    client.release.set()
    await asyncio.gather(owner, queued)
    reset_core_config()


@pytest.mark.asyncio
async def test_deadline_records_retryable_trace_and_linked_udb(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig.model_validate(
        {
            "router": {"tenants": ["acme"]},
            "memory": {
                "udb": {"enabled": True, "fault_spool_enabled": True},
                "brain_reads": {"bulkhead": {"enabled": True, "deadline_ms": 10}},
            },
        }
    )
    set_core_config(config)
    client = CancellableBrainClient()
    for module in (read_memory, read_search, read_synapse):
        monkeypatch.setattr(module, "_get_brain_client", lambda tenant_id, token: client)
    run_id = UUID("20000000-0000-4000-8000-000000000002")
    trace_id = UUID("10000000-0000-4000-8000-000000000001")
    identity = ExecutionIdentity(
        run_id=run_id,
        trace_id=trace_id,
        tenant_id="acme",
        principal_id="agent-a",
        project_id="project-a",
        graph_id="graph-a",
    )
    recorder = InMemoryRunRecorder(identity, CorrelationContext(run_id=run_id, trace_id=trace_id))
    monkeypatch.setattr(read_common, "get_active_run_recorder", lambda: recorder)
    monkeypatch.setattr(read_common, "get_active_runtime_evidence_identity", lambda: identity)

    async def report(**kwargs):
        return FaultRef(UUID("30000000-0000-4000-8000-000000000003"))

    monkeypatch.setattr(read_common, "report_brain_read_fault_evidence", report)
    with pytest.raises(BrainReadDeadlineExceededError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    failure = recorder.control_snapshot().brain_reads[-1]
    assert failure.outcome == "deadline_exceeded"
    assert failure.retryable is True
    assert failure.fault_ref is not None
    reset_core_config()


@pytest.mark.asyncio
async def test_production_executor_cancellation_reaches_sdk_and_cleans_retry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig.model_validate(
        {
            "memory": {
                "udb": {"enabled": True, "fault_spool_enabled": True},
                "brain_reads": {
                    "bulkhead": {"enabled": True},
                    "coalescing": {"enabled": True},
                },
            }
        }
    )
    set_core_config(config)
    client = CancellableBrainClient()
    for module in (read_memory, read_search, read_synapse):
        monkeypatch.setattr(module, "_get_brain_client", lambda tenant_id, token: client)
    monkeypatch.setattr(read_common, "get_active_run_recorder", lambda: None)
    caller = asyncio.create_task(
        executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    )
    await client.entered.wait()
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    await asyncio.wait_for(client.cancelled.wait(), timeout=0.2)

    client.release.set()
    result = await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    assert result["results"] == []
    reset_core_config()


@pytest.mark.asyncio
async def test_authority_keyed_run_cache_hit_p95_is_below_one_millisecond(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = RouterConfig.model_validate(
        {
            "memory": {
                "udb": {"enabled": True, "fault_spool_enabled": True},
                "brain_reads": {"coalescing": {"enabled": True}},
            }
        }
    )
    set_core_config(config)
    client = ControlledBrainClient()
    for module in (read_memory, read_search, read_synapse):
        monkeypatch.setattr(module, "_get_brain_client", lambda tenant_id, token: client)
    monkeypatch.setattr(read_common, "get_active_run_recorder", lambda: None)
    initial = await executors.brain_memory_read_executor(
        state(),
        BrainMemoryReadConfig(search_depth="standard"),
    )
    cached_state = state()
    cached_state["dynamic"] = {
        "_memory_read_cache": initial["_memory_read_cache"],
    }
    samples: list[float] = []
    for _ in range(200):
        started = perf_counter()
        result = await executors.brain_memory_read_executor(
            cached_state,
            BrainMemoryReadConfig(search_depth="standard"),
        )
        samples.append((perf_counter() - started) * 1000.0)
        assert result["cache_hit"] is True
        assert result["brain_read_outcome"] == "cache_hit"
        assert result["brain_read_degraded"] is False
        assert result["brain_read_queue_wait_ms"] == 0
        assert result["brain_read_duration_ms"] == 0

    initial_synapses = await executors.brain_synapse_query_executor(
        state(),
        BrainSynapseQueryConfig(limit=20),
    )
    synapse_state = state()
    synapse_state["dynamic"] = {
        "_synapse_query_cache": initial_synapses["_synapse_query_cache"],
    }
    cached_synapses = await executors.brain_synapse_query_executor(
        synapse_state,
        BrainSynapseQueryConfig(limit=20),
    )
    assert cached_synapses["cache_hit"] is True
    assert cached_synapses["brain_read_outcome"] == "cache_hit"
    assert cached_synapses["brain_read_degraded"] is False
    assert cached_synapses["brain_read_queue_wait_ms"] == 0
    assert cached_synapses["brain_read_duration_ms"] == 0

    samples.sort()
    p95 = samples[int(len(samples) * 0.95) - 1]
    assert p95 <= 1.0
    assert client.fact_limits == [20]
    assert client.history_limits == [5]
    reset_core_config()
