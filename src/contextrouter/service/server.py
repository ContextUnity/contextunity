"""gRPC server for Router Service."""

from __future__ import annotations

import asyncio
import os

import grpc
from contextcore import (
    get_context_unit_logger,
    load_shared_config_from_env,
    router_pb2_grpc,
    setup_logging,
)

from .dispatcher_service import DispatcherService

logger = get_context_unit_logger(__name__)


async def serve():
    """Start the gRPC server for Router Service."""
    config = load_shared_config_from_env()
    setup_logging(config=config, service_name="contextrouter")

    server = grpc.aio.server()

    # Register Dispatcher Service
    dispatcher = DispatcherService()
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    logger.info("Dispatcher Service registered")

    port = os.getenv("ROUTER_PORT", "50050")
    server.add_insecure_port(f"[::]:{port}")

    logger.info(f"Router Service starting on :{port} (ContextUnit Protocol)")
    await server.start()
    await server.wait_for_termination()


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    asyncio.run(serve())
