"""gRPC Server for ContextUnity Admin Service."""

from __future__ import annotations

import os
import logging

import grpc
from django.conf import settings

from contextcore.security import get_security_interceptors, shield_status
from .admin_service import AdminService

logger = logging.getLogger(__name__)


async def serve():
    """Start the Admin gRPC server."""
    # Security interceptors (auto-activated if security enabled)
    interceptors = get_security_interceptors()
    server = grpc.aio.server(interceptors=interceptors)

    # Log security status
    status = shield_status()
    logger.info(
        "Security: enabled=%s, shield=%s",
        status["security_enabled"],
        "active" if status["shield_active"] else "not installed",
    )

    # Initialize AdminService
    admin_service = AdminService(
        brain_endpoint=getattr(
            settings, "CONTEXT_BRAIN_URL", "brain.contextunity.ts.net:50051"
        ),
        redis_url=getattr(settings, "REDIS_URL", "redis://localhost:6379/0"),
    )

    # Register service
    try:
        from contextcore.generated import admin_pb2_grpc

        admin_pb2_grpc.add_AdminServiceServicer_to_server(admin_service, server)
        logger.info("AdminService registered")
    except ImportError:
        try:
            from contextcore import admin_pb2_grpc

            admin_pb2_grpc.add_AdminServiceServicer_to_server(admin_service, server)
            logger.info("AdminService registered (using root import)")
        except ImportError:
            logger.error(
                "admin_pb2_grpc not found. Run compile_protos.sh in contextcore to generate."
            )
            raise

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
