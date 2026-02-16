import asyncio
import logging
from concurrent import futures

import grpc
from contextcore import shield_pb2_grpc
from contextshield.config import load_shield_config
from contextshield.service.shield_service import ShieldService

logger = logging.getLogger(__name__)


async def serve(port: int = 50054, max_workers: int = 10):
    """Start the ContextShield gRPC server."""
    # Load configuration
    config = load_shield_config()
    
    # Configure logging
    logging.basicConfig(
        level=getattr(logging, str(config.log_level).upper(), logging.INFO),
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )

    server = grpc.aio.server(futures.ThreadPoolExecutor(max_workers=max_workers))
    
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
        logger.info("Starting ContextShield Service on %s", listen_addr)
    logger.info(f"Secret Backend: {config.shield_secret_backend}")
    logger.info(f"Encryption Backend: {config.shield_encryption_backend}")
    
    await server.start()
    
    try:
        await server.wait_for_termination()
    except asyncio.CancelledError:
        logger.info("Shutting down Shield Service...")
        await server.stop(5)
