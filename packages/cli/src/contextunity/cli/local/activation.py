"""CLI-owned activation of local service runtime configuration.

Normal service loaders always resolve ``local_mode=False``.  Only the
``contextunity local`` process assembly calls these helpers before constructing
the loopback-only local factories.
"""

from __future__ import annotations

from typing import Literal

LocalServiceName = Literal["brain", "router", "worker", "forge"]


def activate_local_core_config() -> None:
    """Install the CLI-local posture in Core for operator credential handling."""
    from contextunity.core.config import get_core_config

    get_core_config().local_mode = True


def activate_local_service_config(service: LocalServiceName) -> None:
    """Install an in-process local config for one CLI-managed service."""
    if service == "brain":
        from contextunity.brain.core.config import get_core_config, set_core_config

        set_core_config(get_core_config().model_copy(update={"local_mode": True}))
        return
    if service == "router":
        from contextunity.router.core.config import get_core_config, set_core_config

        set_core_config(get_core_config().model_copy(update={"local_mode": True}))
        return
    if service == "worker":
        from contextunity.worker.config import get_config, set_config

        set_config(get_config().model_copy(update={"local_mode": True}))
        return
    if service == "forge":
        from contextunity.forge.config import get_config, set_config

        set_config(get_config().model_copy(update={"local_mode": True}))
        return
    raise ValueError(f"unsupported local service: {service}")


def activate_all_local_service_configs() -> None:
    """Activate the three embedded gRPC services owned by ``local up``."""
    activate_local_core_config()
    for service in ("brain", "router", "worker"):
        activate_local_service_config(service)


__all__ = [
    "LocalServiceName",
    "activate_all_local_service_configs",
    "activate_local_core_config",
    "activate_local_service_config",
]
