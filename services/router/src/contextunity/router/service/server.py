"""gRPC server -- async server lifecycle, reflection, and graceful shutdown for Router."""

from __future__ import annotations

import asyncio
from contextlib import suppress

import grpc
from contextunity.core import (
    get_contextunit_logger,
    router_pb2_grpc,
    setup_logging,
)

from .dispatcher_service import DispatcherService

logger = get_contextunit_logger(__name__)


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
        await brain_transport_pool.begin_shutdown()
        await get_stream_executor_manager().drain_all()
        await brain_transport_pool.close()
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
