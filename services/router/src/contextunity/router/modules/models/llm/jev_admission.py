"""Fail-closed C0 and GraphRun admission for paid System One requests."""

from __future__ import annotations

import threading
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from uuid import UUID

from contextunity.router.core.config.providers import (
    SYSTEM_ONE_MAX_CALL_COST_MICROS,
    SYSTEM_ONE_MAX_CONCURRENT_REQUESTS,
    SYSTEM_ONE_MAX_PROCESS_SPEND_MICROS,
    SYSTEM_ONE_PINNED_MODEL,
    JevAIConfig,
)
from contextunity.router.cortex.router_censor_runtime import RouterCensorRuntime

from ..types import ModelError, ProviderInfo

PINNED_JEV_MODEL = SYSTEM_ONE_PINNED_MODEL
MAX_JEV_INPUT_TOKENS = 64_000
MAX_JEV_CALL_COST_MICROS = SYSTEM_ONE_MAX_CALL_COST_MICROS
_MAX_ACTIVE_JEV_REQUESTS = SYSTEM_ONE_MAX_CONCURRENT_REQUESTS
_MAX_PROCESS_SPEND_MICROS = SYSTEM_ONE_MAX_PROCESS_SPEND_MICROS

_lock = threading.Lock()
_active_requests = 0
_process_spend_reserved_micros = 0
_run_pending_micros: dict[UUID, int] = {}
_run_uncertain_micros: dict[UUID, int] = {}
_admitted_model: ContextVar[str | None] = ContextVar("jev_admitted_model", default=None)


@dataclass(frozen=True, slots=True)
class JevAdmissionSnapshot:
    """Read-only process and GraphRun reservation totals for operational tests."""

    active_requests: int
    process_spend_reserved_micros: int
    pending_by_run: Mapping[UUID, int]
    uncertain_by_run: Mapping[UUID, int]


def _deny(reason: str) -> ModelError:
    return ModelError(
        "Jev provider admission denied",
        provider_info=ProviderInfo(
            provider="jevai",
            model_name=PINNED_JEV_MODEL,
            model_key=f"jevai/{PINNED_JEV_MODEL}",
        ),
        code=reason,
    )


def require_jev_admission(model_name: str) -> None:
    """Require the active paid-call lease before the adapter can send HTTP."""
    if model_name != PINNED_JEV_MODEL or _admitted_model.get() != PINNED_JEV_MODEL:
        raise _deny("JEV_ADMISSION_REQUIRED")


def get_active_graph_run() -> RouterCensorRuntime | None:
    """Read the active GraphRun for paid-provider budget admission."""
    from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
        get_active_router_censor,
    )

    return get_active_router_censor()


def get_jev_admission_snapshot() -> JevAdmissionSnapshot:
    """Return a detached snapshot of active and lifetime reservations."""
    with _lock:
        return JevAdmissionSnapshot(
            active_requests=_active_requests,
            process_spend_reserved_micros=_process_spend_reserved_micros,
            pending_by_run=dict(_run_pending_micros),
            uncertain_by_run=dict(_run_uncertain_micros),
        )


@asynccontextmanager
async def admit_jev_paid_call(config: JevAIConfig) -> AsyncGenerator[None, None]:
    """Reserve the maximum call cost against C0 and the active GraphRun."""
    if not config.enabled:
        raise _deny("JEV_PROVIDER_DISABLED")
    if config.model_name != PINNED_JEV_MODEL or config.allowed_models != (PINNED_JEV_MODEL,):
        raise _deny("JEV_MODEL_UNPRICED")
    if config.max_process_spend_micros < MAX_JEV_CALL_COST_MICROS:
        raise _deny("JEV_PROCESS_SPEND_LIMIT_INVALID")
    if config.max_concurrent_requests > _MAX_ACTIVE_JEV_REQUESTS:
        raise _deny("JEV_CONCURRENCY_LIMIT_INVALID")
    if config.max_process_spend_micros > _MAX_PROCESS_SPEND_MICROS:
        raise _deny("JEV_PROCESS_SPEND_LIMIT_INVALID")

    runtime = get_active_graph_run()
    if runtime is None:
        raise _deny("JEV_GRAPH_RUN_BUDGET_REQUIRED")
    run_id = runtime.identity.run_id
    graph_limit = runtime.policy.max_cost_micros
    if graph_limit < MAX_JEV_CALL_COST_MICROS:
        raise _deny("JEV_GRAPH_RUN_BUDGET_REQUIRED")

    global _active_requests, _process_spend_reserved_micros
    with _lock:
        graph_cost = runtime.recorder.control_snapshot().cost_micros
        graph_reserved = _run_pending_micros.get(run_id, 0) + _run_uncertain_micros.get(run_id, 0)
        if graph_cost + graph_reserved + MAX_JEV_CALL_COST_MICROS > graph_limit:
            raise _deny("JEV_GRAPH_RUN_BUDGET_EXHAUSTED")
        if (
            _process_spend_reserved_micros + MAX_JEV_CALL_COST_MICROS
            > config.max_process_spend_micros
        ):
            raise _deny("JEV_PROCESS_SPEND_LIMIT_EXHAUSTED")
        if _active_requests >= config.max_concurrent_requests:
            raise _deny("JEV_CONCURRENCY_LIMIT_EXHAUSTED")
        _active_requests += 1
        _process_spend_reserved_micros += MAX_JEV_CALL_COST_MICROS
        _run_pending_micros[run_id] = _run_pending_micros.get(run_id, 0) + MAX_JEV_CALL_COST_MICROS

    admission_token = _admitted_model.set(PINNED_JEV_MODEL)
    succeeded = False
    try:
        yield
        succeeded = True
    finally:
        _admitted_model.reset(admission_token)
        with _lock:
            _active_requests -= 1
            pending = _run_pending_micros.get(run_id, 0) - MAX_JEV_CALL_COST_MICROS
            if pending > 0:
                _run_pending_micros[run_id] = pending
            else:
                _run_pending_micros.pop(run_id, None)
            if not succeeded:
                _run_uncertain_micros[run_id] = (
                    _run_uncertain_micros.get(run_id, 0) + MAX_JEV_CALL_COST_MICROS
                )


__all__ = [
    "MAX_JEV_CALL_COST_MICROS",
    "MAX_JEV_INPUT_TOKENS",
    "PINNED_JEV_MODEL",
    "admit_jev_paid_call",
    "get_active_graph_run",
    "get_jev_admission_snapshot",
    "require_jev_admission",
]
