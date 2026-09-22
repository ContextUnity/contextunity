"""Complete internal composition for the central Brain gRPC server."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

import grpc
from contextunity.core import brain_pb2_grpc

from contextunity.brain.core.config import BrainConfig, get_core_config
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.brain.storage.sqlite import SqliteBrainStore

from .brain_service import BrainService
from .interceptors import BrainPermissionInterceptor


class BrainServerReadiness(Protocol):
    """Typed storage readiness owned by one complete server composition."""

    @property
    def storage(self) -> BrainStorageProtocol: ...

    async def ensure_ready(self) -> None: ...


@dataclass(frozen=True)
class VerifiedSqliteReadiness:
    """Confirm a SQLite store constructed its complete schema synchronously."""

    storage: SqliteBrainStore

    async def ensure_ready(self) -> None:
        if not self.storage.db_path.is_file():
            raise RuntimeError("SQLite Brain storage was not initialized during composition")


@dataclass(frozen=True)
class AsyncStorageSchemaReadiness:
    """Run the asynchronous migration-owned schema verification for central storage."""

    storage: BrainStorageProtocol
    vector_dim: int

    async def ensure_ready(self) -> None:
        await self.storage.ensure_schema(vector_dim=self.vector_dim)


@dataclass(frozen=True, init=False)
class BrainServerComposition:
    """One resolved configuration, service, readiness action, and gRPC components."""

    config: BrainConfig
    storage: BrainStorageProtocol
    service: BrainService
    readiness: BrainServerReadiness
    interceptor: BrainPermissionInterceptor
    server: grpc.aio.Server

    def __init__(self, **components: object) -> None:
        del components
        raise TypeError("Brain server compositions must be created by the internal factory")


def _compose(
    config: BrainConfig, storage: BrainStorageProtocol | None = None
) -> BrainServerComposition:
    service = BrainService(storage=storage)
    resolved_storage = service.storage
    readiness: BrainServerReadiness
    if isinstance(resolved_storage, SqliteBrainStore):
        readiness = VerifiedSqliteReadiness(storage=resolved_storage)
    else:
        readiness = AsyncStorageSchemaReadiness(
            storage=resolved_storage,
            vector_dim=config.postgres.vector_dim,
        )
    interceptor = BrainPermissionInterceptor(
        shield_url=config.shield_url,
        config=config,
    )
    server = grpc.aio.server(
        interceptors=[interceptor],
        options=(
            ("grpc.so_reuseport", 1 if config.grpc_reuse_port else 0),
            ("grpc.max_send_message_length", 50 * 1024 * 1024),
            ("grpc.max_receive_message_length", 50 * 1024 * 1024),
        ),
    )
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    composition = object.__new__(BrainServerComposition)
    object.__setattr__(composition, "config", config)
    object.__setattr__(composition, "storage", resolved_storage)
    object.__setattr__(composition, "service", service)
    object.__setattr__(composition, "readiness", readiness)
    object.__setattr__(composition, "interceptor", interceptor)
    object.__setattr__(composition, "server", server)
    return composition


def create_brain_server_composition(
    *, config: BrainConfig, storage: BrainStorageProtocol
) -> BrainServerComposition:
    """Compose one explicit non-PostgreSQL Brain server with its resolved config."""
    if get_core_config() is not config:
        raise ValueError("Brain server composition requires the active resolved Brain config")
    return _compose(config, storage)


def _production_auth_from_manifest(config: BrainConfig) -> tuple[str, bool]:
    """Resolve Brain's project identity and Shield posture from its configured manifest."""
    from contextunity.core.exceptions import ConfigurationError

    manifest_path = config.manifest_path
    if not manifest_path.strip():
        if config.consolidation.enabled:
            raise ConfigurationError(
                "Brain consolidation requires CU_MANIFEST_PATH for the shared Brain and Worker project identity"
            )
        return "contextbrain", False

    from contextunity.core.manifest.models import ContextUnityProject
    from contextunity.core.sdk.bootstrap.manifest import load_manifest

    raw = load_manifest(manifest_path)
    if raw is None:
        raise ConfigurationError(f"Brain manifest could not be loaded: {manifest_path}")
    try:
        manifest = ContextUnityProject.model_validate(raw)
    except Exception as exc:
        raise ConfigurationError(f"Brain manifest validation failed: {exc}") from exc
    shield_enabled = bool(manifest.services.shield and manifest.services.shield.enabled)
    return manifest.project.id, shield_enabled


def create_production_brain_server_composition() -> BrainServerComposition:
    """Compose the canonical PostgreSQL-backed production Brain server."""
    config = get_core_config()
    from contextunity.core.signing import configure_service_signing_backend

    project_id, shield_enabled = _production_auth_from_manifest(config)
    configure_service_signing_backend(
        config.security,
        project_id=project_id,
        local_mode=config.local_mode,
        shield_enabled=shield_enabled,
        shield_url=config.shield_url,
        service_name="brain",
        allowed_tenants=tuple(tenant.strip() for tenant in config.tenants if tenant.strip()),
    )
    return _compose(config)


__all__ = [
    "AsyncStorageSchemaReadiness",
    "BrainServerComposition",
    "BrainServerReadiness",
    "VerifiedSqliteReadiness",
    "create_brain_server_composition",
    "create_production_brain_server_composition",
]
