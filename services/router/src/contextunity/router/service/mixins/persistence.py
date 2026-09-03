"""Persistence mixin — Redis-backed registration recovery."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, ContextUnityError

from contextunity.router.core import get_core_config
from contextunity.router.modules.observability.external_telemetry import (
    validate_oss_direct_registration_set,
)
from contextunity.router.service.mixins.execution.types import (
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)
from contextunity.router.service.registration_projection import (
    registered_project_config_from_persisted,
)
from contextunity.router.service.registration_redis import (
    RegistrationRedisStore,
    open_registration_redis_store,
)
from contextunity.router.service.registration_replay_validation import (
    replay_persisted_project,
    validate_persisted_project_identity,
)

logger = get_contextunit_logger(__name__)
_REGISTRATION_HASH_FIELD = "__registration_hash"


def _validate_restored_project_set(project_ids: set[str]) -> None:
    try:
        validate_oss_direct_registration_set(
            get_core_config().observability_export,
            project_ids,
        )
    except ValueError as exc:
        raise ConfigurationError("restored projects violate OSS-direct posture") from exc


class PersistenceMixin:
    """Mixin providing Redis-backed registration persistence and recovery."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: ProjectConfigMap = {}
    _project_tools: ProjectToolMap = {}
    _project_router_callbacks: RouterCallbackMap = {}

    if TYPE_CHECKING:
        from contextunity.router.service.payloads import GraphEntry

        def _deregister_project(self, _project_id: str) -> list[str]: ...
        def _register_graph(
            self,
            _project_id: str,
            _graph_config: GraphEntry,
            *,
            available_tools: set[str] | None = None,
        ) -> str:
            del available_tools
            raise NotImplementedError

    async def _open_registration_store(self) -> RegistrationRedisStore | None:
        """Open typed registration Redis store (override in tests)."""
        return await open_registration_redis_store()

    async def _persist_registration(self, project_id: str, payload: dict[str, object]) -> None:
        """Save registration payload to Redis for restart recovery."""
        store = await self._open_registration_store()
        if not store:
            return
        try:
            await store.persist(project_id, payload)
            logger.debug("Persisted registration for '%s' to Redis", project_id)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to persist registration to Redis: %s", e)
        finally:
            await store.close()

    async def _persist_registration_atomic(
        self,
        project_id: str,
        payload: dict[str, object],
        *,
        manifest_hash: str,
    ) -> None:
        """Persist bundle and manifest hash in one transaction.

        Atomic MULTI/EXEC write so a restart can never observe a registration
        bundle without its ``:hash`` sidecar. If Redis is unavailable the write
        is skipped (in-memory state is still serving).
        """
        store = await self._open_registration_store()
        if not store:
            return
        try:
            await store.persist_registration_atomic(
                project_id,
                payload,
                manifest_hash=manifest_hash,
            )
            logger.debug("Atomically persisted registration for '%s' to Redis", project_id)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed atomic registration persist to Redis: %s", e)
        finally:
            await store.close()

    async def _remove_persisted_registration(self, project_id: str):
        """Remove persisted registration (and associated hash) from Redis."""
        store = await self._open_registration_store()
        if not store:
            return
        try:
            deleted = await store.remove(project_id)
            logger.debug(
                "Removed persisted registration for '%s' (deleted=%s)", project_id, deleted
            )
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to remove registration from Redis: %s", e)
        finally:
            await store.close()

    @staticmethod
    def _to_restore_error(project_id: str, exc: Exception) -> ContextUnityError:
        """Normalize restore failures to ContextUnityError for stable logging."""
        if isinstance(exc, ContextUnityError):
            return exc
        return ConfigurationError(
            message=f"Invalid persisted registration payload for project '{project_id}'",
            project_id=project_id,
            cause=str(exc),
        )

    async def _check_manifest_hash(self, project_id: str, current_hash: str) -> bool:
        """Check the atomic hash sidecar before attempting payload replay."""
        if not current_hash:
            return False

        store = await self._open_registration_store()
        if not store:
            return False
        try:
            stored_hash = await store.read_hash(project_id)
            if stored_hash == current_hash:
                return True
            payload = await store.load_payload(store.project_key(project_id))
            if payload is None:
                return False
            embedded_hash = payload.get(_REGISTRATION_HASH_FIELD)
            return isinstance(embedded_hash, str) and embedded_hash == current_hash
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to check manifest hash in Redis: %s", e)
            return False
        finally:
            await store.close()

    async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None:
        """Save the new manifest hash to Redis."""
        if not new_hash:
            return

        store = await self._open_registration_store()
        if not store:
            return
        try:
            await store.write_hash(project_id, new_hash)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to save manifest hash to Redis: %s", e)
        finally:
            await store.close()

    async def restore_registrations(self):
        """Restore all project registrations from Redis.

        Called once during server startup to recover state after restart.
        """
        store = await self._open_registration_store()
        if not store:
            logger.warning("Redis not available — no registrations to restore")
            return

        try:
            keys = await store.list_registration_keys()
            if not keys:
                logger.debug("No persisted registrations found in Redis")
                return

            logger.info("Restoring %d project registration(s) from Redis...", len(keys))

            for key in keys:
                if key.endswith(":hash"):
                    continue
                key_project_id = key.split(":", 2)[-1]
                try:
                    payload = await store.load_payload(key)
                    if payload is None:
                        logger.warning("Persisted payload is not a JSON object, skipping.")
                        await store.remove(key_project_id)
                        continue
                    validate_persisted_project_identity(key_project_id, payload)
                    graph_name = replay_persisted_project(
                        key_project_id,
                        payload,
                        project_tools=self._project_tools,
                        project_graphs=self._project_graphs,
                        project_router_callbacks=self._project_router_callbacks,
                        project_configs=self._project_configs,
                        register_graph=self._register_graph,
                        deregister_project=self._deregister_project,
                        validate_project_set=_validate_restored_project_set,
                        build_project_config=registered_project_config_from_persisted,
                    )

                    logger.debug(
                        "Restored project '%s': %d tools, graph=%s",
                        key_project_id,
                        len(self._project_tools[key_project_id]),
                        graph_name,
                    )
                except Exception as e:  # graceful-degrade: Redis optional, continue without
                    restore_error = self._to_restore_error(key_project_id, e)
                    logger.warning(
                        "Skipped restoring project '%s' and deleted stale Redis record (%s): %s",
                        key_project_id,
                        restore_error.code,
                        restore_error.message,
                    )
                    await self._remove_persisted_registration(key_project_id)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.error("Failed to scan Redis for registrations: %s", e)
        finally:
            await store.close()

    async def _restore_project_from_persistence(self, project_id: str) -> bool:
        """Restore one project registration from Redis when hash idempotency needs in-memory state."""
        store = await self._open_registration_store()
        if not store:
            return False
        remove_stale_registration = False
        try:
            payload = await store.load_payload(store.project_key(project_id))
            if payload is None:
                remove_stale_registration = True
                return False
            _ = replay_persisted_project(
                project_id,
                payload,
                project_tools=self._project_tools,
                project_graphs=self._project_graphs,
                project_router_callbacks=self._project_router_callbacks,
                project_configs=self._project_configs,
                register_graph=self._register_graph,
                deregister_project=self._deregister_project,
                validate_project_set=_validate_restored_project_set,
                build_project_config=registered_project_config_from_persisted,
            )
            return True
        except Exception as exc:
            remove_stale_registration = True
            logger.warning(
                "Failed to restore project '%s' from persistence during hash match: %s",
                project_id,
                exc,
            )
            return False
        finally:
            if remove_stale_registration:
                try:
                    await store.remove(project_id)
                except Exception as exc:
                    logger.warning(
                        "Failed to remove stale registration for '%s': %s",
                        project_id,
                        exc,
                    )
            await store.close()


__all__ = ["PersistenceMixin"]
