"""Server entry point for gRPC service."""

from __future__ import annotations

import asyncio

import grpc
from contextunity.core import (
    brain_pb2_grpc,
    get_contextunit_logger,
    setup_logging,
)
from contextunity.core.config import get_core_config as get_shared_config

from .brain_service import BrainService

logger = get_contextunit_logger(__name__)


async def serve():
    """Start the gRPC server."""
    from contextunity.brain.core.config import get_core_config

    get_core_config()  # Load service config once; port and rest from env
    config = get_shared_config()
    setup_logging(config=config, service_name="contextunity.brain")

    # Load Brain-specific config for security settings
    from contextunity.brain.core import get_core_config

    brain_config = get_core_config()

    # Build interceptor list: security + domain permission checks
    from .interceptors import BrainPermissionInterceptor

    interceptors = []
    interceptors.append(BrainPermissionInterceptor(shield_url=config.shield_url))

    server = grpc.aio.server(
        interceptors=interceptors,
        options=(
            ("grpc.so_reuseport", 1 if config.grpc_reuse_port else 0),
            ("grpc.max_send_message_length", 50 * 1024 * 1024),
            ("grpc.max_receive_message_length", 50 * 1024 * 1024),
        ),
    )

    brain = BrainService()

    # Ensure schema exists on startup (idempotent — uses IF NOT EXISTS)
    await brain.storage.ensure_schema(
        include_commerce=True,
        vector_dim=brain_config.postgres.vector_dim,
    )

    brain_pb2_grpc.add_BrainServiceServicer_to_server(brain, server)

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    heartbeat_task = await start_grpc_server(
        server,
        "brain",
        brain_config.port,
        host=brain_config.host,
        instance_name=brain_config.instance_name,
        tenants=brain_config.tenants,
    )

    await graceful_shutdown(server, "Brain", heartbeat_task=heartbeat_task)


if __name__ == "__main__":
    # .env loaded in serve() via get_core_config()
    asyncio.run(serve())
