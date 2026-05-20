"""Bidirectional gRPC streaming for federated tool execution.

Provides ``run_stream_loop`` (persistent BiDi ``ToolExecutorStream``)
and ``stream_with_heartbeat`` (keepalive wrapper for streaming RPCs).
"""

from .bidi import FederatedToolCallContext, run_stream_loop
from .heartbeat import stream_with_heartbeat

__all__ = [
    "run_stream_loop",
    "FederatedToolCallContext",
    "stream_with_heartbeat",
]
