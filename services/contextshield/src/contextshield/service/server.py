import asyncio
import logging
from concurrent import futures

import grpc
from contextcore import shield_pb2_grpc
from contextcore.security import get_security_interceptors
from contextshield.config import load_shield_config
from contextshield.service.interceptors import ShieldPermissionInterceptor
from contextshield.service.shield_service import ShieldService

logger = logging.getLogger(__name__)


async def serve(port: int = 50054, max_workers: int = 10):
    """Start the ContextShield gRPC server."""
    # Load configuration
    config = load_shield_config()

    # Configure logging
    logging.basicConfig(
        level=getattr(logging, str(config.log_level).upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    )

    # Security interceptors (token validation + enforcement)
    interceptors = get_security_interceptors()
    interceptors.append(ShieldPermissionInterceptor())

    server = grpc.aio.server(
        futures.ThreadPoolExecutor(max_workers=max_workers),
        interceptors=interceptors,
    )

    # Add Shield Service
    shield_service = ShieldService(config)
    shield_pb2_grpc.add_ShieldServiceServicer_to_server(shield_service, server)

    listen_addr = f"[::]:{port}"

    from contextcore.grpc_utils import create_server_credentials

    tls_creds = create_server_credentials()
    if tls_creds:
        server.add_secure_port(listen_addr, tls_creds)
        logger.info("Starting ContextShield Service on %s with TLS", listen_addr)
    else:
        server.add_insecure_port(listen_addr)
        logger.info("Starting ContextShield Service on %s (insecure)", listen_addr)

    logger.info("Secret Backend: %s", config.shield_secret_backend)
    logger.info("Encryption Backend: %s", config.shield_encryption_backend)
    logger.info(
        "Security: interceptors=%d (ShieldPermissionInterceptor active)",
        len(interceptors),
    )

    await server.start()

    # Register in Redis for service discovery
    import os

    from contextcore import register_service

    instance_name = os.getenv("SHIELD_INSTANCE_NAME", "default")
    heartbeat_task = await register_service(
        service="shield",
        instance=instance_name,
        endpoint=f"localhost:{port}",
        tenants=[],
        metadata={"port": port},
    )

    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        logger.info("Shutting down Shield Service...")
        await server.stop(5)
        if heartbeat_task:
            heartbeat_task.cancel()
