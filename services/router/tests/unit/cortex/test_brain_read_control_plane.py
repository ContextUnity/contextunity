"""Brain-read control-plane concurrency, exactness and policy tests."""

from __future__ import annotations

import asyncio
import time
from dataclasses import replace

import grpc
import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.grpc_errors import get_grpc_status_code
from contextunity.core.search_cells import SearchCellsSummary, SearchScope
from contextunity.core.tokens import ContextToken

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.config.main import RouterConfig
from contextunity.router.cortex.brain_reads import (
    BrainReadAuthority,
    BrainReadCoalescerFullError,
    BrainReadControlPlane,
    BrainReadDeadlineExceededError,
    BrainReadQueueFullError,
    CellSearchRead,
    SearchCellsResult,
    get_brain_read_control_plane,
    request_identity,
)
from contextunity.router.cortex.brain_reads.bulkhead import BrainReadBulkhead
from contextunity.router.cortex.brain_reads.coalescer import (
    ExactBrainReadCoalescer,
    WaiterCleanupState,
    WaiterCleanupTransition,
    waiter_cleanup_transition,
)
from contextunity.router.cortex.brain_reads.policy import (
    BrainReadPressure,
    BrainReadPressureSource,
    RetrievalDegradationPolicy,
)
from contextunity.router.cortex.brain_reads.run_cache import (
    install_brain_read_run_cache,
    reset_brain_read_run_cache,
)

from .brain_read_control_support import (
    FinalWaiterCleanupBarrier,
    create_brain_read_coalescer_for_test,
)


def _result() -> SearchCellsResult:
    return SearchCellsResult(
        cells=(),
        summary=SearchCellsSummary(
            decision="applied",
            effective_scope=SearchScope(mode="tenant"),
        ),
    )


def authority(tenant: str) -> BrainReadAuthority:
    token = ContextToken(
        token_id=f"token-{tenant}",
        permissions=("brain:read",),
        allowed_tenants=(tenant,),
        user_id=f"user-{tenant}",
        agent_id="agent",
    )
    return BrainReadAuthority.from_token(
        token=token,
        tenant_id=tenant,
        visibility_scope=f"user:user-{tenant}",
    )


def request(tenant: str, query: str = "q", limit: int = 20) -> CellSearchRead:
    return CellSearchRead(
        authority=authority(tenant),
        query_text=query,
        limit=limit,
        source_types=("default",),
        scope=SearchScope(mode="tenant"),
        requested_depth="deep",
        effective_depth="deep",
        run_constraint="run:test",
    )


class _SaturatedPressureSource(BrainReadPressureSource):
    def snapshot(self, tenant_id: str) -> BrainReadPressure:
        _ = tenant_id
        return BrainReadPressure(
            active_global=1,
            active_tenant=1,
            waiting_global=0,
            waiting_tenant=0,
            global_limit=1,
            tenant_limit=1,
            queue_limit=1,
            tenant_queue_limit=1,
        )


def plane(
    *,
    deadline_ms: int = 500,
    degradation: bool = False,
    global_limit: int = 4,
    saturated_pressure: bool = False,
) -> BrainReadControlPlane:
    return BrainReadControlPlane(
        bulkhead=BrainReadBulkhead(
            enabled=True,
            global_limit=global_limit,
            per_tenant_limit=2,
            max_queue=100,
            per_tenant_queue_limit=50,
        ),
        coalescer=ExactBrainReadCoalescer(
            enabled=True,
            max_inflight=100,
            per_tenant_max_inflight=50,
        ),
        policy=RetrievalDegradationPolicy(
            enabled=degradation,
            pressure_threshold=0.5,
            high_pressure_threshold=0.9,
            max_steps=2,
        ),
        deadline_ms=deadline_ms,
        pressure_source=_SaturatedPressureSource() if saturated_pressure else None,
    )


def test_exact_identity_separates_authority_version_depth_and_run() -> None:
    base = request("a")
    assert request_identity(base) == request_identity(base)
    assert request_identity(base) != request_identity(replace(base, run_constraint="run:other"))
    assert request_identity(base) != request_identity(
        replace(base, request_schema_version="contextunity.brain-read.cell-search/v3")
    )
    assert request_identity(base) != request_identity(replace(base, effective_depth="standard"))
    assert request_identity(base) != request_identity(
        replace(base, scope=SearchScope(mode="exact", path="system.other"))
    )
    assert request_identity(base) != request_identity(
        replace(base, scope=SearchScope(mode="exact", path="system"))
    )
    assert request_identity(base) != request_identity(
        replace(
            base,
            scope=SearchScope(mode="descendants", path="system", max_depth=1),
        )
    )
    different_visibility = replace(
        base,
        authority=replace(base.authority, visibility_scope="tenant"),
    )
    assert request_identity(base) != request_identity(different_visibility)


def test_production_token_cannot_select_test_tenant() -> None:
    token = ContextToken(
        token_id="production",
        permissions=("brain:read",),
        allowed_tenants=("tenant-a",),
    )
    with pytest.raises(SecurityError, match="outside verified token authority"):
        BrainReadAuthority.from_token(
            token=token,
            tenant_id="_test",
            visibility_scope="tenant",
        )


def test_brain_read_capacity_errors_preserve_canonical_grpc_status() -> None:
    assert get_grpc_status_code(BrainReadQueueFullError()) is grpc.StatusCode.RESOURCE_EXHAUSTED
    assert (
        get_grpc_status_code(BrainReadDeadlineExceededError()) is grpc.StatusCode.DEADLINE_EXCEEDED
    )
    assert get_grpc_status_code(BrainReadCoalescerFullError()) is grpc.StatusCode.RESOURCE_EXHAUSTED


def test_config_replacement_rebuilds_control_plane_singleton() -> None:
    reset_core_config()
    first = get_brain_read_control_plane()
    config = RouterConfig.model_validate(
        {
            "memory": {
                "udb": {"enabled": True, "fault_spool_enabled": True},
                "brain_reads": {"coalescing": {"enabled": True}},
            }
        }
    )
    set_core_config(config)
    second = get_brain_read_control_plane()
    assert second is not first
    assert second.coalescer.enabled is True
    reset_core_config()


@pytest.mark.asyncio
async def test_exact_duplicates_share_one_owner_without_cross_tenant_join() -> None:
    control = plane()
    calls = 0
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        nonlocal calls
        assert isinstance(resolved, CellSearchRead)
        calls += 1
        entered.set()
        await release.wait()
        return _result()

    first = asyncio.create_task(control.execute(request("a"), operation))
    await entered.wait()
    second = asyncio.create_task(control.execute(request("a"), operation))
    foreign = asyncio.create_task(control.execute(request("b"), operation))
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(first, second, foreign)
    assert calls == 2
    assert {results[0][1].outcome, results[1][1].outcome} == {"executed", "coalesced"}
    assert results[0][1].degraded is False
    assert results[1][1].degraded is False
    assert results[2][1].request.authority.tenant_id == "b"


@pytest.mark.asyncio
async def test_run_cache_reuses_only_applied_results_and_resets_between_runs() -> None:
    control = plane()
    calls = 0

    async def operation(resolved: object) -> SearchCellsResult:
        nonlocal calls
        assert isinstance(resolved, CellSearchRead)
        calls += 1
        return _result()

    cache, token = install_brain_read_run_cache()
    try:
        _, first = await control.execute(request("a"), operation)
        _, second = await control.execute(request("a"), operation)
        assert first.outcome == "executed"
        assert second.outcome == "cache_hit"
        assert calls == 1
    finally:
        reset_brain_read_run_cache(cache, token)

    next_cache, next_token = install_brain_read_run_cache()
    try:
        _, third = await control.execute(request("a"), operation)
        assert third.outcome == "executed"
        assert calls == 2
    finally:
        reset_brain_read_run_cache(next_cache, next_token)


@pytest.mark.asyncio
async def test_degradation_and_coalescing_are_recorded_independently() -> None:
    control = plane(degradation=True, saturated_pressure=True)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        entered.set()
        await release.wait()
        return _result()

    owner = asyncio.create_task(control.execute(request("a"), operation))
    await entered.wait()
    joiner = asyncio.create_task(control.execute(request("a"), operation))
    await asyncio.sleep(0)
    release.set()
    results = await asyncio.gather(owner, joiner)

    assert {item[1].outcome for item in results} == {"executed", "coalesced"}
    assert all(item[1].degraded for item in results)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            WaiterCleanupState(waiters=2, owner_completed=True),
            WaiterCleanupTransition(
                remaining_waiters=1,
                cancel_owner=False,
                remove_entry=True,
            ),
        ),
        (
            WaiterCleanupState(waiters=1, owner_completed=False),
            WaiterCleanupTransition(
                remaining_waiters=0,
                cancel_owner=True,
                remove_entry=True,
            ),
        ),
        (
            WaiterCleanupState(waiters=2, owner_completed=False),
            WaiterCleanupTransition(
                remaining_waiters=1,
                cancel_owner=False,
                remove_entry=False,
            ),
        ),
    ],
)
def test_completed_entry_is_not_reused_before_last_waiter_cleanup(
    state: WaiterCleanupState,
    expected: WaiterCleanupTransition,
) -> None:
    """Completed owners are evicted even while another waiter still cleans up."""
    assert waiter_cleanup_transition(state) == expected


@pytest.mark.asyncio
async def test_completed_entry_is_not_reused_before_waiter_cleanup() -> None:
    """A later identical execute starts a new owner while cleanup is paused."""
    barrier = FinalWaiterCleanupBarrier()
    control = plane()
    control.coalescer = create_brain_read_coalescer_for_test(barrier=barrier)
    calls = 0
    owner_operation_completed = asyncio.Event()
    second_operation_entered = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        nonlocal calls
        assert isinstance(resolved, CellSearchRead)
        calls += 1
        if calls == 1:
            owner_operation_completed.set()
        else:
            second_operation_entered.set()
        return _result()

    owner = asyncio.create_task(control.execute(request("a"), operation))
    await owner_operation_completed.wait()
    await barrier.entered.wait()
    assert not owner.done()

    later = asyncio.create_task(control.execute(request("a"), operation))
    await second_operation_entered.wait()
    assert calls == 2

    barrier.release.set()
    executions = await asyncio.gather(owner, later)
    assert [execution.outcome for _, execution in executions] == ["executed", "executed"]


@pytest.mark.asyncio
async def test_coalescer_capacity_rejects_distinct_request() -> None:
    control = plane()
    control.coalescer = ExactBrainReadCoalescer(
        enabled=True,
        max_inflight=1,
        per_tenant_max_inflight=1,
    )
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        entered.set()
        await release.wait()
        return _result()

    owner = asyncio.create_task(control.execute(request("a", query="one"), operation))
    await entered.wait()
    with pytest.raises(BrainReadCoalescerFullError):
        await control.execute(request("a", query="two"), operation)
    release.set()
    await owner


@pytest.mark.asyncio
async def test_coalescer_per_tenant_capacity_preserves_capacity_for_other_tenant() -> None:
    control = plane()
    control.coalescer = ExactBrainReadCoalescer(
        enabled=True,
        max_inflight=2,
        per_tenant_max_inflight=1,
    )
    entered_a = asyncio.Event()
    entered_b = asyncio.Event()
    release = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        if resolved.authority.tenant_id == "a":
            entered_a.set()
        else:
            entered_b.set()
        await release.wait()
        return _result()

    tenant_a = asyncio.create_task(control.execute(request("a", query="one"), operation))
    await entered_a.wait()
    with pytest.raises(BrainReadCoalescerFullError):
        await control.execute(request("a", query="two"), operation)
    tenant_b = asyncio.create_task(control.execute(request("b", query="one"), operation))
    await entered_b.wait()

    release.set()
    await asyncio.gather(tenant_a, tenant_b)


@pytest.mark.asyncio
async def test_joiner_cancellation_does_not_cancel_shared_owner() -> None:
    control = plane()
    entered = asyncio.Event()
    release = asyncio.Event()

    async def operation(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        entered.set()
        await release.wait()
        return _result()

    owner = asyncio.create_task(control.execute(request("a"), operation))
    await entered.wait()
    joiner = asyncio.create_task(control.execute(request("a"), operation))
    await asyncio.sleep(0)
    joiner.cancel()
    await asyncio.gather(joiner, return_exceptions=True)
    assert not owner.done()
    release.set()
    await owner


@pytest.mark.asyncio
async def test_last_waiter_cancellation_clears_owner_for_retry() -> None:
    control = plane()
    entered = asyncio.Event()

    async def blocked(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        entered.set()
        await asyncio.Event().wait()
        return _result()

    caller = asyncio.create_task(control.execute(request("a"), blocked))
    await entered.wait()
    caller.cancel()
    await asyncio.gather(caller, return_exceptions=True)

    async def succeeds(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        return _result()

    result, _ = await control.execute(request("a"), succeeds)
    assert isinstance(result, SearchCellsResult)


@pytest.mark.asyncio
async def test_one_deadline_includes_queue_wait() -> None:
    control = plane(deadline_ms=25, global_limit=1)
    async with control.bulkhead.acquire("blocker", deadline_at=time.monotonic() + 1):
        started = time.monotonic()
        with pytest.raises(BrainReadDeadlineExceededError):
            await control.execute(
                request("a"),
                lambda resolved: asyncio.sleep(0, result=_result()),
            )
        assert time.monotonic() - started < 0.08


@pytest.mark.asyncio
async def test_degradation_changes_concrete_request_not_only_evidence() -> None:
    control = plane(degradation=True, saturated_pressure=True)
    seen: list[CellSearchRead] = []

    async def operation(resolved: object) -> SearchCellsResult:
        assert isinstance(resolved, CellSearchRead)
        seen.append(resolved)
        return _result()

    _, execution = await control.execute(request("a", limit=20), operation)
    assert seen[0].effective_depth == "shallow"
    assert seen[0].limit == 3
    assert execution.outcome == "executed"
    assert execution.degraded is True


@pytest.mark.asyncio
async def test_fifty_reads_preserve_tenant_results_and_limits() -> None:
    control = plane(
        deadline_ms=2_000,
        degradation=True,
        saturated_pressure=True,
    )
    active = {"a": 0, "b": 0}
    maxima = {"a": 0, "b": 0}
    latencies_ms: list[float] = []

    async def run(tenant: str, index: int) -> tuple[str, int]:
        started = time.perf_counter()

        async def operation(resolved: object) -> SearchCellsResult:
            assert isinstance(resolved, CellSearchRead)
            active[tenant] += 1
            maxima[tenant] = max(maxima[tenant], active[tenant])
            await asyncio.sleep(0.001)
            active[tenant] -= 1
            return _result()

        _, execution = await control.execute(
            request(tenant, query=str(index)),
            operation,
        )
        latencies_ms.append((time.perf_counter() - started) * 1000.0)
        return execution.request.authority.tenant_id, index

    values = await asyncio.gather(
        *(run("a", i) for i in range(25)),
        *(run("b", i) for i in range(25)),
    )
    assert values == [("a", i) for i in range(25)] + [("b", i) for i in range(25)]
    assert maxima == {"a": 2, "b": 2}
    latencies_ms.sort()
    assert latencies_ms[int(len(latencies_ms) * 0.95) - 1] <= 50.0


def test_router_reuses_the_core_search_cells_aggregate_contract() -> None:
    from contextunity.core.search_cells import SearchCellsResult as CoreSearchCellsResult

    from contextunity.router.cortex.brain_reads.contracts import (
        SearchCellsResult as RouterSearchCellsResult,
    )

    assert RouterSearchCellsResult is CoreSearchCellsResult


pytestmark = pytest.mark.ordinary
