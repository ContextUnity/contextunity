"""gRPC server for Router Service."""

from __future__ import annotations

import asyncio
import os

import grpc
from contextcore import (
    get_context_unit_logger,
    load_shared_config_from_env,
    register_service,
    router_pb2_grpc,
    setup_logging,
)
from contextcore.security import get_security_interceptors, shield_status

from .dispatcher_service import DispatcherService

logger = get_context_unit_logger(__name__)


async def serve():
    """Start the gRPC server for Router Service. Config: .env loaded only via Config.load() (single entry)."""
    from contextrouter.core.config import Config

    Config.load()  # Load service .env once
    config = load_shared_config_from_env()
    setup_logging(config=config, service_name="contextrouter")

    server = grpc.aio.server(interceptors=get_security_interceptors())

    # Log security status
    sec = shield_status()
    sec_log = logger.info if sec["security_enabled"] else logger.warning
    sec_log(
        "Security: enabled=%s, shield=%s",
        sec["security_enabled"],
        "active" if sec["shield_active"] else "not installed",
    )

    # Register Dispatcher Service
    dispatcher = DispatcherService()
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    logger.info("Dispatcher Service registered")

    port = os.getenv("ROUTER_PORT", "50050")
    instance_name = os.getenv("ROUTER_INSTANCE_NAME", "default")
    server.add_insecure_port(f"[::]:{port}")

    logger.info(f"Router Service starting on :{port} (instance={instance_name})")
    await server.start()

    # Register in Redis for service discovery
    tenants_raw = os.getenv("ROUTER_TENANTS", "")
    tenants = [t.strip() for t in tenants_raw.split(",") if t.strip()] if tenants_raw else []

    heartbeat_task = await register_service(
        service="router",
        instance=instance_name,
        endpoint=f"localhost:{port}",
        tenants=tenants,
        metadata={"port": int(port)},
    )

    try:
        await server.wait_for_termination()
    finally:
        if heartbeat_task:
            heartbeat_task.cancel()


if __name__ == "__main__":
    # .env loaded in Config.load() when router runs; no load_dotenv here (single config entry)
    asyncio.run(serve())
