"""contextunity.view service configuration."""

from __future__ import annotations

from contextunity.core.config import (
    ServiceConfig,
    ServiceConfigRegistry,
    load_service_config,
)
from pydantic import Field


class ViewConfig(ServiceConfig):
    """contextunity.view service configuration."""

    # Server settings (override default)
    port: int = 50056
    debug: bool = False

    # View-specific fields
    django_secret_key: str = Field(
        default="dev-insecure-key-change-in-production",
        description="Django cryptographic signing key",
    )
    postgres_dsn: str = Field(
        default="",
        description="PostgreSQL DSN for the shared Brain database",
    )
    django_allowed_hosts: str = Field(
        default="*",
        description="Comma-separated allowed hosts or wildcard for Django settings",
    )


def load_config(config_path: str | None = None) -> ViewConfig:
    """Load view config through the unified config loader."""
    env_mappings = {
        "DJANGO_SECRET_KEY": "django_secret_key",
        "POSTGRES_DSN": "postgres_dsn",
        "DJANGO_ALLOWED_HOSTS": "django_allowed_hosts",
    }

    return load_service_config(
        ViewConfig, "view", env_mappings=env_mappings, config_path=config_path
    )


_registry = ServiceConfigRegistry(load_config)

get_config = _registry.get
reset_config = _registry.reset

__all__ = ["ViewConfig", "get_config", "load_config", "reset_config"]
