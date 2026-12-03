"""gRPC Worker server bootstrap."""

from __future__ import annotations

import asyncio

import grpc

# Fail-closed: service MUST NOT start without gRPC contracts.
from contextunity.core import get_contextunit_logger, worker_pb2_grpc

from .config import get_config, resolve_runtime_endpoints, set_config

logger = get_contextunit_logger(__name__)


async def _stop_background_task(task: asyncio.Task[None] | None, *, label: str) -> None:
    """Cancel and await a background task."""
    if task is None or task.done():
        return
    _ = task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass
    except Exception as exc:  # graceful-degrade: shutdown must continue
        logger.warning("Background %s stopped with error: %s", label, exc)


async def serve() -> None:
    """Start gRPC serve; co-start Temporal pollers if ``WORKER_ENGINE=temporal``."""
    from contextunity.core import (
        get_contextunit_logger,
        setup_logging,
    )

    # Pure config load, then one mesh resolution at process start.
    cfg = resolve_runtime_endpoints(get_config())
    set_config(cfg)
    setup_logging(config=cfg, service_name="contextunity.worker")
    svc_logger = get_contextunit_logger(__name__)

    # Build interceptor list: security + domain permission checks
    from .interceptors import WorkerPermissionInterceptor

    interceptors: list[grpc.aio.ServerInterceptor] = [
        WorkerPermissionInterceptor(
            shield_url=cfg.shield_url,
            config=cfg,
        ),
    ]

    server = grpc.aio.server(
        interceptors=interceptors,
        options=(("grpc.so_reuseport", 1 if cfg.grpc_reuse_port else 0),),
    )

    # Register Worker Service
    from .service import WorkerService

    worker_service = WorkerService()
    worker_pb2_grpc.add_WorkerServiceServicer_to_server(worker_service, server)
    svc_logger.info("Worker Service registered (engine=%s)", cfg.worker_engine)

    port = cfg.port

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    runtime_handle = await start_grpc_server(
        server,
        "worker",
        port,
        host=cfg.host,
        redis_url=cfg.redis.url,
        config=cfg,
    )

    temporal_task: asyncio.Task[None] | None = None
    shutting_down = asyncio.Event()

    async def _supervise_pollers() -> None:
        """Any poller exit not caused by shutdown (incl. import, cancel) is NOT_SERVING."""
        try:
            from .core.worker import run_workers

            await run_workers()
        except (Exception, asyncio.CancelledError) as exc:
            if shutting_down.is_set():
                raise  # _stop_background_task owns shutdown cancellation and cleanup errors
            svc_logger.error("Temporal pollers exited with %s: %s", type(exc).__name__, exc, exc_info=exc)
        else:
            svc_logger.error("Temporal pollers task ended unexpectedly without error")
        if runtime_handle.health is not None:
            await runtime_handle.health.set_not_serving()

    if cfg.worker_engine == "temporal":
        temporal_task = asyncio.create_task(_supervise_pollers(), name="worker-temporal-pollers")
        svc_logger.info(
            "Co-started Temporal queue pollers in this process (TEMPORAL_HOST=%s)",
            cfg.temporal_host,
        )
    else:
        svc_logger.info(
            "PATH L engine=%s: gRPC only (no Temporal pollers in this process)",
            cfg.worker_engine,
        )

    async def _before_stop() -> None:
        shutting_down.set()
        await _stop_background_task(temporal_task, label="temporal pollers")

    await graceful_shutdown(
        server,
        "Worker",
        runtime_handle=runtime_handle,
        before_stop=_before_stop,
    )


if __name__ == "__main__":
    asyncio.run(serve())


__all__ = ["serve"]
