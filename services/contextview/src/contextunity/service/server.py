"""gRPC Server for ContextUnity Admin Service."""

from __future__ import annotations

import asyncio
import logging
import os
import signal

import grpc
from contextcore.security import get_security_interceptors, shield_status
from django.conf import settings

from .admin_service import AdminService

logger = logging.getLogger(__name__)


async def serve():
    """Start the Admin gRPC server."""
    # Security interceptors (auto-activated if security enabled)
    interceptors = get_security_interceptors()
    server = grpc.aio.server(interceptors=interceptors)

    # Log security status
    status = shield_status()
    sec_log = logger.info if status["security_enabled"] else logger.warning
    sec_log(
        "Security: enabled=%s, shield=%s",
        status["security_enabled"],
        "active" if status["shield_active"] else "not installed",
    )

    # Initialize AdminService
    admin_service = AdminService(
        brain_endpoint=getattr(settings, "CONTEXT_BRAIN_URL", "brain.contextunity.ts.net:50051"),
        redis_url=getattr(settings, "REDIS_URL", "redis://localhost:6379/0"),
    )

    # Register service
    from contextcore import admin_pb2_grpc

    admin_pb2_grpc.add_AdminServiceServicer_to_server(admin_service, server)
    logger.info("AdminService registered")

    # Start server (port from config.settings only)
    port = settings.ADMIN_PORT

    from contextcore.grpc_utils import create_server_credentials

    tls_creds = create_server_credentials()
    if tls_creds:
        server.add_secure_port(f"[::]:{port}", tls_creds)
        logger.info("ContextUnity Admin Service starting on :%s with TLS", port)
    else:
        server.add_insecure_port(f"[::]:{port}")
        logger.info("ContextUnity Admin Service starting on :%s", port)
    await server.start()

    # Register in Redis for service discovery
    from contextcore import register_service

    instance_name = os.getenv("ADMIN_INSTANCE_NAME", "default")
    heartbeat_task = await register_service(
        service="admin",
        instance=instance_name,
        endpoint=f"localhost:{port}",
        tenants=[],
        metadata={"port": port},
    )

    # Graceful shutdown on SIGINT/SIGTERM
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _shutdown_handler():
        logger.info("Shutdown signal received, stopping Admin Service...")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _shutdown_handler)

    await stop_event.wait()
    logger.info("Stopping gRPC server (5s grace)...")
    await server.stop(grace=5)
    if heartbeat_task:
        heartbeat_task.cancel()
    logger.info("Admin Service stopped.")


if __name__ == "__main__":
    import asyncio

    import django

    # Setup Django
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    asyncio.run(serve())
