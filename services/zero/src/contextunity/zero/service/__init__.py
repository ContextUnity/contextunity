"""contextunity.zero gRPC Service — standalone privacy proxy server.

Implements the ZeroService proto using ContextUnit as the transport envelope.
Wraps the ProxyService for actual privacy operations.

Usage:
    # Standalone server
    python -m contextunity.zero --port 50053

    # As sidecar (imported)
    from contextunity.zero.service import serve
    await serve(port=50053)
"""

from __future__ import annotations

from .server import serve
from .servicer import ZeroServicer

__all__ = ["ZeroServicer", "serve"]
