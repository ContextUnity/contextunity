"""Process-local runtime handle ownership, lookup, and fail-closed cleanup."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.service_health import (
    ServiceDegradationTransition,
    ServiceHealthTarget,
    ServiceRuntimeIdentity,
)
from contextunity.core.service_health.runtime import (
    ServiceDegradationPublisherProtocol,
    ServiceRuntimeHandle,
    get_service_runtime_handle,
    install_service_runtime_handle,
    remove_service_runtime_handle,
    reset_service_runtime_registry,
    try_get_service_degradation_publisher,
)

pytestmark = pytest.mark.unit

_RUNTIME = UUID("00000000-0000-4000-8000-000000000455")
_SERVICE = "worker"


class _Publisher:
    def submit(self, transition: ServiceDegradationTransition) -> bool:
        del transition
        return True

    def submit_reconciliation(
        self,
        transitions: tuple[ServiceDegradationTransition, ...],
    ) -> bool:
        del transitions
        return True

    async def report(self, transition: ServiceDegradationTransition) -> bool:
        del transition
        return True

    async def report_many(
        self,
        transitions: tuple[ServiceDegradationTransition, ...],
    ) -> bool:
        del transitions
        return True

    async def reconcile(
        self,
        transitions: tuple[ServiceDegradationTransition, ...],
    ) -> bool:
        del transitions
        return True

    async def close(self) -> None:
        return None


def _handle() -> ServiceRuntimeHandle:
    publisher: ServiceDegradationPublisherProtocol = _Publisher()
    return ServiceRuntimeHandle(
        identity=ServiceRuntimeIdentity(
            environment="local",
            service=_SERVICE,
            instance="default",
            runtime_id=_RUNTIME,
            target=ServiceHealthTarget(
                transport="grpc",
                health_service="contextunity.worker.WorkerService",
            ),
        ),
        health=None,
        heartbeat_task=None,
        publisher=publisher,
    )


def test_runtime_handle_install_lookup_and_exact_cleanup() -> None:
    reset_service_runtime_registry()
    try:
        handle = _handle()
        install_service_runtime_handle(handle)
        assert get_service_runtime_handle(_SERVICE) is handle
        assert try_get_service_degradation_publisher(_SERVICE) is handle.publisher

        wrong_runtime = UUID("00000000-0000-4000-8000-000000000999")
        assert not remove_service_runtime_handle(_SERVICE, runtime_id=wrong_runtime)
        assert get_service_runtime_handle(_SERVICE) is handle
        assert remove_service_runtime_handle(_SERVICE, runtime_id=_RUNTIME)
        assert get_service_runtime_handle(_SERVICE) is None
    finally:
        reset_service_runtime_registry()


def test_duplicate_process_service_handle_fails_closed() -> None:
    reset_service_runtime_registry()
    try:
        handle = _handle()
        install_service_runtime_handle(handle)
        with pytest.raises(RuntimeError, match="already installed"):
            install_service_runtime_handle(handle)
        assert get_service_runtime_handle(_SERVICE) is handle
    finally:
        reset_service_runtime_registry()
