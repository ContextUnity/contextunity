"""gRPC client utilities for Router."""

from __future__ import annotations

import logging
import os
from typing import Optional

from contextcore import WorkerClient, ContextToken

logger = logging.getLogger(__name__)

# Global client instances
_worker_client: Optional[WorkerClient] = None


async def get_worker_client(token: Optional[ContextToken] = None) -> WorkerClient:
    """Get or create Worker gRPC client.
    
    Args:
        token: Optional ContextToken for authorization
    
    Returns:
        WorkerClient instance
    """
    global _worker_client
    
    if _worker_client is None:
        worker_url = os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
        _worker_client = WorkerClient(host=worker_url, mode="grpc", token=token)
    elif token and _worker_client.token != token:
        # Update token if different
        worker_url = os.getenv("CONTEXT_WORKER_URL", "localhost:50052")
        _worker_client = WorkerClient(host=worker_url, mode="grpc", token=token)
    
    return _worker_client


__all__ = ["get_worker_client"]
