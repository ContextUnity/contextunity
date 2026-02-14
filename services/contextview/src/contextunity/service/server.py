"""gRPC Server for ContextUnity Admin Service."""

from __future__ import annotations

import logging
import os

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
    server.add_insecure_port(f"[::]:{port}")

    logger.info(f"ContextUnity Admin Service starting on :{port}")
    await server.start()
    await server.wait_for_termination()


if __name__ == "__main__":
    import asyncio

    import django

    # Setup Django
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    asyncio.run(serve())
