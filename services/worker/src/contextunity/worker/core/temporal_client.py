"""Shared Temporal client construction for Worker runtimes."""

from __future__ import annotations

from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter


async def connect_temporal_client(host: str) -> Client:
    """Connect with the converter required by typed workflow/activity contracts."""
    return await Client.connect(host, data_converter=pydantic_data_converter)


__all__ = ["connect_temporal_client"]
