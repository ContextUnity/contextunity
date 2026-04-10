"""gRPC Server for ContextUnity Admin Service."""

from __future__ import annotations

import asyncio
import os

import grpc
from contextunity.core import get_context_unit_logger
from django.conf import settings

from .admin_service import AdminService
from .interceptors import ViewPermissionInterceptor

logger = get_context_unit_logger(__name__)


async def serve():
    """Start the Admin gRPC server."""
    # Security interceptors (auto-activated if security enabled)
    from contextunity.core.config import get_core_config

    shield_url = getattr(get_core_config(), "shield_grpc_url", "")
    interceptors = [ViewPermissionInterceptor(shield_url=shield_url)]
    server = grpc.aio.server(
        interceptors=interceptors,
        options=(("grpc.so_reuseport", 1 if get_core_config().grpc_reuse_port else 0),),
    )

    # Initialize AdminService
    from contextunity.view.core.endpoints import get_brain_endpoint

    admin_service = AdminService(
        brain_endpoint=get_brain_endpoint(),
        redis_url=getattr(settings, "REDIS_URL", "redis://localhost:6379/0"),
    )

    # Register service
    from contextunity.core import admin_pb2_grpc

    admin_pb2_grpc.add_AdminServiceServicer_to_server(admin_service, server)
    logger.info("AdminService registered")

    # Start server (port from config.settings only)
    port = settings.ADMIN_PORT

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    heartbeat_task = await start_grpc_server(server, "admin", port)

    await graceful_shutdown(server, "Admin", heartbeat_task=heartbeat_task)


if __name__ == "__main__":
    import asyncio

    import django

    # Setup Django
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    django.setup()

    asyncio.run(serve())
