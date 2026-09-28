"""gRPC server -- async server lifecycle, reflection, and graceful shutdown for Router."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

import grpc
from contextunity.core import (
    get_contextunit_logger,
    router_pb2_grpc,
    setup_logging,
)

from contextunity.router.cortex.consolidation.service import ConsolidationTimer

from .dispatcher_service import DispatcherService

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import (
        BrainTransportPool,
    )

logger = get_contextunit_logger(__name__)


def _consume_consolidation_task(task: asyncio.Task[None]) -> None:
    """Retrieve a detached timer result without logging exception contents."""
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        logger.warning(
            "Router Engram consolidation timer stopped with an error",
            extra={"failure_type": type(error).__name__},
        )


async def drain_consolidation_task(
    timer: ConsolidationTimer,
    task: asyncio.Task[None],
    *,
    timeout_seconds: float,
) -> None:
    """Stop and drain the timer within a configured grace and cancellation bound."""
    timer.stop()
    try:
        done, pending = await asyncio.wait({task}, timeout=timeout_seconds)
    except asyncio.CancelledError:
        task.cancel()
        task.add_done_callback(_consume_consolidation_task)
        raise

    if pending:
        logger.warning(
            "Router Engram consolidation timer exceeded its shutdown bound; cancelling",
            extra={"timeout_seconds": timeout_seconds},
        )
        task.cancel()
        try:
            done, pending = await asyncio.wait({task}, timeout=timeout_seconds)
        except asyncio.CancelledError:
            task.add_done_callback(_consume_consolidation_task)
            raise
        if pending:
            logger.warning(
                "Router Engram consolidation timer did not drain after cancellation",
                extra={"timeout_seconds": timeout_seconds},
            )
            task.add_done_callback(_consume_consolidation_task)
            raise RuntimeError(
                "Router Engram consolidation timer remains active; preserving Brain transport during shutdown"
            )

    if done:
        _consume_consolidation_task(task)


async def close_brain_transport_after_consolidation(
    timer: ConsolidationTimer | None,
    task: asyncio.Task[None] | None,
    brain_transport_pool: BrainTransportPool,
    *,
    timeout_seconds: float,
) -> None:
    """Keep Brain available until the consolidation timer has drained."""
    if timer is not None and task is not None:
        await drain_consolidation_task(timer, task, timeout_seconds=timeout_seconds)
    await brain_transport_pool.begin_shutdown()
    await brain_transport_pool.close()


def start_consolidation_timer_if_enabled(
    dispatcher: DispatcherService,
    *,
    enabled: bool,
) -> tuple[ConsolidationTimer | None, asyncio.Task[None] | None]:
    """Create the background timer only when its default-off runtime gate is on."""
    if not enabled:
        return None, None
    timer = dispatcher.consolidation_timer()
    task = asyncio.create_task(timer.run_forever(), name="router-engram-consolidation")
    return timer, task


async def serve():
    """Start the gRPC server for Router Service."""
    from contextunity.router.core import set_core_config
    from contextunity.router.core.config import get_core_config, resolve_runtime_endpoints

    # Pure config load, then one mesh resolution at process start (not on every
    # get_core_config() in tests or helpers).
    startup_config = get_core_config()
    cfg = resolve_runtime_endpoints(startup_config)
    set_core_config(cfg)
    from contextunity.router.cortex.compiler.platform_tools.brain.transport_pool import (
        BrainTransportPool,
        install_brain_transport_pool,
    )

    brain_transport_pool = BrainTransportPool(
        channel_config=cfg,
        configured_brain_host=startup_config.brain_url,
        resolved_brain_host=cfg.brain_url,
    )
    install_brain_transport_pool(brain_transport_pool)

    setup_logging(config=cfg, service_name="contextunity.router")

    # Silence chatty third-party loggers
    import logging as _logging

    get_contextunit_logger("httpx").setLevel(_logging.WARNING)

    # Build interceptor list: security + domain permission checks
    from .interceptors import RouterPermissionInterceptor

    interceptors: list[grpc.aio.ServerInterceptor] = [
        RouterPermissionInterceptor(
            shield_url=cfg.shield_url,
            config=cfg,
        )
    ]

    server = grpc.aio.server(
        interceptors=interceptors,
        options=(
            ("grpc.so_reuseport", 1 if cfg.grpc_reuse_port else 0),
            ("grpc.max_send_message_length", 50 * 1024 * 1024),
            ("grpc.max_receive_message_length", 50 * 1024 * 1024),
        ),
    )

    # Register Dispatcher Service
    dispatcher = DispatcherService()
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    logger.info("Dispatcher Service registered")

    port = cfg.port

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    # Validate and perform a configured one-time import before binding the
    # service port: a malformed legacy source must fail startup cleanly rather
    # than leave an accepting Router without its durability owner.
    fault_spool_stop = asyncio.Event()
    fault_spool_task: asyncio.Task[None] | None = None
    consolidation_timer: ConsolidationTimer | None = None
    consolidation_task: asyncio.Task[None] | None = None
    if cfg.memory.udb.enabled and cfg.memory.udb.fault_spool_enabled:
        from contextunity.router.cortex.fault_spool import (
            import_router_legacy_fault_spool,
            run_router_fault_spool_loop,
        )

        await import_router_legacy_fault_spool()

    runtime_handle = await start_grpc_server(
        server,
        "router",
        port,
        host=cfg.host,
        instance_name=cfg.router.instance_name,
        tenants=cfg.router.tenants,
        redis_url=cfg.redis.url,
        config=cfg,
    )

    # Restore persisted project registrations from Redis
    await dispatcher.restore_registrations()

    consolidation_timer, consolidation_task = start_consolidation_timer_if_enabled(
        dispatcher,
        enabled=cfg.memory.engram_consolidation.enabled,
    )

    # Start this Router process's bounded local replay loop after registration restore.
    if cfg.memory.udb.enabled and cfg.memory.udb.fault_spool_enabled:
        from contextunity.router.cortex.fault_spool import run_router_fault_spool_loop

        fault_spool_task = asyncio.create_task(
            run_router_fault_spool_loop(fault_spool_stop),
            name="router-fault-spool-replay",
        )

    # Wait for shutdown signal, drain streams, stop server.
    from contextunity.router.service.stream_executors import get_stream_executor_manager

    async def _before_stop() -> None:
        if consolidation_timer is not None:
            consolidation_timer.stop()
        fault_spool_stop.set()
        if fault_spool_task is not None:
            try:
                await asyncio.wait_for(
                    asyncio.shield(fault_spool_task),
                    timeout=cfg.memory.udb.fault_spool.writer_lease_seconds,
                )
            except TimeoutError:
                logger.warning("Router FaultSpool replay task did not stop before its lease window")
                fault_spool_task.cancel()
                with suppress(asyncio.CancelledError):
                    await fault_spool_task
        await get_stream_executor_manager().drain_all()
        await close_brain_transport_after_consolidation(
            consolidation_timer,
            consolidation_task,
            brain_transport_pool,
            timeout_seconds=cfg.memory.engram_consolidation.timeout_seconds,
        )
        from contextunity.router.modules.observability.external_telemetry_runtime import (
            shutdown_external_telemetry,
        )

        await shutdown_external_telemetry()

    await graceful_shutdown(
        server,
        "Router",
        runtime_handle=runtime_handle,
        before_stop=_before_stop,
    )


if __name__ == "__main__":
    # .env loaded in load_service_config() when router runs; no load_dotenv here
    asyncio.run(serve())
