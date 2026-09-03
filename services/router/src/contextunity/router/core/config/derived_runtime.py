"""Lifecycle reset for Router runtime resources derived from core config."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger

if TYPE_CHECKING:
    from .main import RouterConfig


def resolve_runtime_endpoints(config: RouterConfig) -> RouterConfig:
    """Resolve service endpoints after pure Router configuration loading."""
    from contextunity.core.discovery import resolve_service_endpoint

    from .main import RouterConfig

    logger = get_contextunit_logger(__name__)
    brain_endpoint = resolve_service_endpoint(
        "brain", configured_host=config.brain_url, default_host="localhost:50051"
    )
    worker_endpoint = resolve_service_endpoint(
        "worker", configured_host=config.worker_url, default_host="localhost:50052"
    )
    shield_endpoint = resolve_service_endpoint(
        "shield", configured_host=config.shield_url, default_host="localhost:50054"
    )
    data = config.model_dump()
    data["brain_url"] = brain_endpoint
    data["worker_url"] = worker_endpoint
    data["shield_url"] = shield_endpoint
    logger.info(
        "Service endpoints resolved: brain=%s, worker=%s, shield=%s",
        brain_endpoint or "(none)",
        worker_endpoint or "(none)",
        shield_endpoint or "(disabled)",
    )
    return RouterConfig.model_validate(data)


def publish_config_and_reset_runtime(publish: Callable[[], None]) -> None:
    """Publish config and invalidate each derived runtime at its owner boundary."""
    from contextunity.router.cortex.brain_reads import reset_brain_read_control_plane
    from contextunity.router.cortex.fault_spool import reset_router_fault_spool
    from contextunity.router.cortex.memory.auto_extract_coordination import (
        reset_auto_extract_coordinator,
    )
    from contextunity.router.service.shield_check import publish_shield_config_change

    publish_shield_config_change(publish)
    reset_auto_extract_coordinator()
    reset_brain_read_control_plane()
    reset_router_fault_spool()
