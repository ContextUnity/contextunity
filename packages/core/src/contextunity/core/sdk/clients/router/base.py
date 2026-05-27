"""Shared utilities for the Router client.

Provides ``build_default_metadata()`` for injecting tenant context into
Router request payloads. Auth metadata is handled by ``BaseServiceClient``.
"""

from __future__ import annotations

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.sdk.identity import get_tenant_id

from ...contextunit import ContextUnit

logger = get_contextunit_logger(__name__)


def build_default_metadata() -> dict[str, str]:
    """Build default metadata dict with tenant_id and platform.

    Returns:
        dict[str, str]: A dictionary containing the results.
    """
    from contextunity.core.config import get_core_config

    config = get_core_config()

    meta: dict[str, str] = {"tenant_id": get_tenant_id()}
    if config.cu_platform:
        meta["platform"] = config.cu_platform

    return meta


__all__ = [
    "ContextUnit",
    "build_default_metadata",
    "logger",
]
