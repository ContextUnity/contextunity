"""Construct and run the Shield gRPC server with permission interception."""

from concurrent import futures

import grpc
from contextunity.core import get_contextunit_logger, setup_logging, shield_pb2_grpc
from contextunity.shield.config import load_shield_config
from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
from contextunity.shield.service.shield_service import ShieldService

logger = get_contextunit_logger(__name__)


async def serve(port: int | None = None, max_workers: int = 10):
    """Start Shield gRPC service and wait for graceful shutdown.

    Args:
        port: Listening port; ``None`` or zero uses the configured port.
        max_workers: Size of the thread pool supplied to gRPC.
    """
    # Load configuration
    config = load_shield_config()

    port = port or config.port

    # Configure logging (contextunity.core standard)
    setup_logging(config=config, service_name="contextunity.shield")

    # Security interceptors (token validation + enforcement)
    interceptors = [ShieldPermissionInterceptor(config=config)]

    server = grpc.aio.server(
        futures.ThreadPoolExecutor(max_workers=max_workers),
        interceptors=interceptors,
        options=(("grpc.so_reuseport", 1 if config.grpc_reuse_port else 0),),
    )

    # Add Shield Service
    shield_service = ShieldService(config)
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(shield_service, server)

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    runtime_handle = await start_grpc_server(
        server,
        "shield",
        port,
        host=config.host,
        redis_url=config.redis.url,
        config=config,
    )

    logger.info("Secret Backend: %s", config.shield_secret_backend)
    logger.info("Encryption Backend: %s", config.shield_encryption_backend)

    await graceful_shutdown(server, "Shield", runtime_handle=runtime_handle)
