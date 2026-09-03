"""Shared Temporal client construction for Worker runtimes."""

from __future__ import annotations

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter


async def connect_temporal_client(host: str) -> Client:
    """Connect using Worker config and the typed workflow/activity converter."""
    from contextunity.worker.config import get_config

    return await Client.connect(
        host,
        namespace=get_config().temporal_namespace,
        data_converter=pydantic_data_converter,
    )


__all__ = ["connect_temporal_client"]
