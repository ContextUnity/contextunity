"""Router gRPC service -- DispatcherService implementation, interceptors, and server lifecycle."""

from .dispatcher_service import DispatcherService
from .server import serve

__all__ = ["DispatcherService", "serve"]
