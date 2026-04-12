from concurrent import futures

import grpc
from contextunity.core import get_contextunit_logger, load_shared_config_from_env, setup_logging, shield_pb2_grpc
from contextunity.shield.config import load_shield_config
from contextunity.shield.service.interceptors import ShieldPermissionInterceptor
from contextunity.shield.service.shield_service import ShieldService

logger = get_contextunit_logger(__name__)


async def serve(port: int = 50054, max_workers: int = 10):
    """Start the contextunity.shield gRPC server."""
    # Load configuration
    config = load_shield_config()

    # Configure logging (contextunity.core standard)
    shared_config = load_shared_config_from_env()
    setup_logging(config=shared_config, service_name="contextunity.shield")

    # Security interceptors (token validation + enforcement)
    interceptors = []
    interceptors.append(ShieldPermissionInterceptor())

    server = grpc.aio.server(
        futures.ThreadPoolExecutor(max_workers=max_workers),
        interceptors=interceptors,
        options=(("grpc.so_reuseport", 1 if config.grpc_reuse_port else 0),),
    )

    # Add Shield Service
    shield_service = ShieldService(config)
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(shield_service, server)

    from contextunity.core.grpc_utils import graceful_shutdown, start_grpc_server

    heartbeat_task = await start_grpc_server(server, "shield", port)

    logger.info("Secret Backend: %s", config.shield_secret_backend)
    logger.info("Encryption Backend: %s", config.shield_encryption_backend)

    await graceful_shutdown(server, "Shield", heartbeat_task=heartbeat_task)
