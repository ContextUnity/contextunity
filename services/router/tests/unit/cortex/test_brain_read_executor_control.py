"""Production executor integration for concrete degradation and Trace evidence."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from dataclasses import replace

import pytest
from contextunity.core import sdk as brain_sdk
from contextunity.core.search_cells import SearchCellsGateOffError, SearchScope
from contextunity.core.tokens import ContextToken

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.brain_reads import (
    BrainReadAuthority,
    BrainReadDeadlineExceededError,
    BrainReadQueueFullError,
    MemoryRead,
    request_identity,
)
from contextunity.router.cortex.compiler.platform_tools.brain import (
    executors,
)
from contextunity.router.cortex.compiler.platform_tools.brain.client import BrainClientProtocol
from contextunity.router.cortex.compiler.platform_tools.brain.schemas import (
    BrainMemoryReadConfig,
    BrainSearchConfig,
    BrainSynapseQueryConfig,
)
from contextunity.router.cortex.types import GraphState

from .brain_read_control_support import CancellableBrainReadClient, ControlledBrainReadClient


def state(*, tenant_id: str = "acme") -> GraphState:
    token = ContextToken(
        token_id="token-a",
        permissions=("brain:read", "memory:read"),
        allowed_tenants=(tenant_id,),
        user_id="user-a",
        agent_id="agent-a",
    )
    return {
        "messages": [],
        "metadata": {},
        "__token__": token,
        "tenant_id": tenant_id,
        "session_id": "",
        "platform": "test",
        "access_token": token,
        "iteration": 0,
        "max_iterations": 1,
        "allowed_tools": [],
        "denied_tools": [],
        "trace_id": "10000000-0000-4000-8000-000000000001",
        "_start_ts": 0.0,
        "_last_node": "memory-node",
        "final_output": {},
        "structured_output": "",
        "intermediate_results": {},
        "_raw_output": "",
        "dynamic": {"query": "bounded", "brain_read_pressure": 100},
    }


def install_public_brain_sdk(monkeypatch: pytest.MonkeyPatch, client: BrainClientProtocol) -> None:
    """Compose the executors through the public Brain SDK constructor."""

    def build_client(
        host: str | None = None,
        token: ContextToken | None = None,
        tenant_id: str | None = None,
        auth_backend: object | None = None,
    ) -> BrainClientProtocol:
        del host, token, auth_backend
        if isinstance(client, ControlledBrainReadClient) and tenant_id is not None:
            client.constructor_tenants.append(tenant_id)
        return client

    monkeypatch.setattr(brain_sdk, "BrainClient", build_client)


@pytest.fixture()
def controlled_runtime(
    monkeypatch: pytest.MonkeyPatch,
) -> Generator[ControlledBrainReadClient]:
    config = RouterConfig.model_validate(
        {
            "router": {"tenants": ["acme", "globex"]},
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
    client = ControlledBrainReadClient()
    install_public_brain_sdk(monkeypatch, client)

    yield client
    reset_core_config()


@pytest.mark.asyncio
async def test_negative_evidence_reporting_fails_typed_when_no_durable_ref(
    controlled_runtime: ControlledBrainReadClient,
) -> None:
    client = controlled_runtime
    client.search_error = ConnectionError("brain unavailable")
    for tenant_id in ("acme", "globex"):
        with pytest.raises(ConnectionError, match="brain unavailable"):
            await executors.brain_memory_read_executor(
                state(tenant_id=tenant_id),
                BrainMemoryReadConfig(search_depth="deep", facts_limit=50, last_n=10),
            )
    assert [occurrence.tenant_id for occurrence in client.occurrences] == ["acme", "globex"]
    assert [occurrence.comparison_key.tenant_id for occurrence in client.occurrences] == [
        "acme",
        "globex",
    ]
    assert client.constructor_tenants == ["acme", "acme", "globex", "globex"]


@pytest.mark.asyncio
async def test_controlled_search_unavailability_requires_durable_evidence(
    controlled_runtime: ControlledBrainReadClient,
) -> None:
    client = controlled_runtime
    client.search_error = ConnectionError("brain unavailable")
    with pytest.raises(ConnectionError, match="brain unavailable"):
        await executors.brain_search_executor(
            state(),
            BrainSearchConfig(top_k=20),
        )
    occurrence = client.occurrences[-1]
    assert occurrence.tenant_id == "acme"
    assert occurrence.fault_code == "brain.search.unavailable"


@pytest.mark.asyncio
async def test_gate_off_is_traced_without_udb_fault(
    controlled_runtime: ControlledBrainReadClient,
) -> None:
    client = controlled_runtime
    client.gate_off = True

    with pytest.raises(SearchCellsGateOffError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))

    assert client.occurrences == []


@pytest.mark.asyncio
async def test_controlled_memory_gate_off_has_no_udb_occurrence(
    controlled_runtime: ControlledBrainReadClient,
) -> None:
    client = controlled_runtime
    client.gate_off = True

    with pytest.raises(SearchCellsGateOffError):
        await executors.brain_memory_read_executor(state(), BrainMemoryReadConfig())

    assert client.occurrences == []


def test_memory_read_request_identity_separates_scope_run_and_authority() -> None:
    token = ContextToken(
        token_id="token-acme",
        user_id="user-a",
        permissions=("brain:read",),
        allowed_tenants=("acme",),
    )
    authority = BrainReadAuthority.from_token(
        token=token, tenant_id="acme", visibility_scope="user:user-a"
    )
    request = MemoryRead(
        authority=authority,
        user_id="user-a",
        query_text="same canonical query",
        include_facts=True,
        include_conversation_history=True,
        facts_limit=20,
        history_limit=5,
        scope_path=None,
        scope=SearchScope(mode="tenant"),
        requested_depth="standard",
        effective_depth="standard",
        run_constraint="run:one",
    )
    globex_token = ContextToken(
        token_id="token-globex",
        user_id="user-a",
        permissions=("brain:read",),
        allowed_tenants=("globex",),
    )
    globex_authority = BrainReadAuthority.from_token(
        token=globex_token, tenant_id="globex", visibility_scope="user:user-a"
    )

    identity = request_identity(request)
    exact_scope_request = replace(
        request,
        scope_path="acme.session",
        scope=SearchScope(mode="exact", path="acme.session"),
    )
    assert request_identity(exact_scope_request) != request_identity(
        replace(exact_scope_request, scope=SearchScope(mode="tenant"))
    )
    assert identity != request_identity(replace(request, run_constraint="run:two"))
    assert identity != request_identity(replace(request, authority=globex_authority))


@pytest.mark.asyncio
async def test_caller_pressure_cannot_degrade_claimed_executors(
    controlled_runtime: ControlledBrainReadClient,
) -> None:
    client = controlled_runtime
    search = await executors.brain_search_executor(state(), BrainSearchConfig(top_k=20))
    memory = await executors.brain_memory_read_executor(
        state(),
        BrainMemoryReadConfig(search_depth="deep", facts_limit=50, last_n=10),
    )
    synapses = await executors.brain_synapse_query_executor(
        state(),
        BrainSynapseQueryConfig(limit=20),
    )

    assert client.search_limits == [20, 50]
    assert client.fact_limits == []
    assert client.history_limits == [10]
    assert client.synapse_limits == [20]
    assert search["brain_read_effective_depth"] == "deep"
    assert memory["brain_read_effective_depth"] == "deep"
    assert synapses["brain_read_effective_depth"] == "research"
    assert client.occurrences == []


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
                        "max_queue": 0,
                        "per_tenant_queue_limit": 0,
                    }
                },
            },
        }
    )
    set_core_config(config)
    client = CancellableBrainReadClient()
    install_public_brain_sdk(monkeypatch, client)
    owner = asyncio.create_task(
        executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    )
    await client.entered.wait()
    with pytest.raises(BrainReadQueueFullError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=6))
    occurrence = client.occurrences[-1]
    assert occurrence.tenant_id == "acme"
    assert occurrence.fault_code == "brain.read.queue_full"
    client.release.set()
    await owner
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
    client = CancellableBrainReadClient()
    install_public_brain_sdk(monkeypatch, client)
    with pytest.raises(BrainReadDeadlineExceededError):
        await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    occurrence = client.occurrences[-1]
    assert occurrence.tenant_id == "acme"
    assert occurrence.fault_code == "brain.read.deadline_exceeded"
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
    client = CancellableBrainReadClient()
    install_public_brain_sdk(monkeypatch, client)
    caller = asyncio.create_task(
        executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    )
    await client.entered.wait()
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert client.cancelled.is_set()

    client.release.set()
    result = await executors.brain_search_executor(state(), BrainSearchConfig(top_k=5))
    assert result["results"] == []
    reset_core_config()


pytestmark = pytest.mark.ordinary
