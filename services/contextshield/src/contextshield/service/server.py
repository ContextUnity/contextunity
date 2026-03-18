from concurrent import futures

import grpc
from contextcore import get_context_unit_logger, load_shared_config_from_env, setup_logging, shield_pb2_grpc
from contextcore.security import get_security_interceptors
from contextshield.config import load_shield_config
from contextshield.service.interceptors import ShieldPermissionInterceptor
from contextshield.service.shield_service import ShieldService

logger = get_context_unit_logger(__name__)


async def serve(port: int = 50054, max_workers: int = 10):
    """Start the ContextShield gRPC server."""
    # Load configuration
    config = load_shield_config()

    # Configure logging (contextcore standard)
    shared_config = load_shared_config_from_env()
    setup_logging(config=shared_config, service_name="contextshield")

    # Security interceptors (token validation + enforcement)
    interceptors = get_security_interceptors()
    interceptors.append(ShieldPermissionInterceptor())

    server = grpc.aio.server(
        futures.ThreadPoolExecutor(max_workers=max_workers),
        interceptors=interceptors,
        options=(("grpc.so_reuseport", 1 if config.grpc_reuse_port else 0),),
    )

    # Add Shield Service
    shield_service = ShieldService(config)
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(shield_service, server)

    from contextcore.grpc_utils import graceful_shutdown, start_grpc_server

    heartbeat_task = await start_grpc_server(server, "shield", port)

    logger.info("Secret Backend: %s", config.shield_secret_backend)
    logger.info("Encryption Backend: %s", config.shield_encryption_backend)

    await graceful_shutdown(server, "Shield", heartbeat_task=heartbeat_task)
