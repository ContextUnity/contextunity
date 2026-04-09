"""ContextZero gRPC Server.

Instantiates and runs the ZeroServicer inside a gRPC async server.
"""

from __future__ import annotations

import grpc
from contextcore import get_context_unit_logger, zero_pb2_grpc

from contextzero.config import ZeroConfig, get_config
from contextzero.service.servicer import ZeroServicer

logger = get_context_unit_logger(__name__)


async def serve(
    port: int = 50053,
    config: ZeroConfig | None = None,
    max_workers: int = 10,
) -> None:
    """Start the ContextZero gRPC server.

    Args:
        port: Port to listen on (default: 50053).
        config: ZeroConfig (default: from environment).
        max_workers: Max concurrent request handlers.
    """
    from contextzero.service.interceptors import ZeroPermissionInterceptor

    cfg = config or get_config()
    interceptor = ZeroPermissionInterceptor()
    server = grpc.aio.server(
        interceptors=[interceptor],
        options=(("grpc.so_reuseport", 1 if cfg.grpc_reuse_port else 0),),
    )

    servicer = ZeroServicer(config=cfg)
    zero_pb2_grpc.add_ZeroServiceServicer_to_server(servicer, server)

    from contextcore.grpc_utils import graceful_shutdown, start_grpc_server

    heartbeat_task = await start_grpc_server(server, "zero", port)

    await graceful_shutdown(server, "Zero", heartbeat_task=heartbeat_task)
