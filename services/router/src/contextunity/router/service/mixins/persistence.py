"""Persistence mixin — Redis-backed registration recovery."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, ContextUnityError

from contextunity.router.core import get_core_config
from contextunity.router.service.mixins.execution.types import (
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
    TenantConfigMap,
)
from contextunity.router.service.payloads import GraphEntry

logger = get_contextunit_logger(__name__)

# Redis key prefix for persisted registrations
_REDIS_PREFIX = "router:registrations"


def _validate_graph_key_field_consistency(
    graph_key: str,
    field_name: str,
    field_value: str | None,
) -> None:
    if field_value is not None and field_value != graph_key:
        raise ConfigurationError(
            message=(
                f"Graph entry {field_name} '{field_value}' does not match its map key "
                f"'{graph_key}'. The map key is the canonical graph id."
            )
        )


class PersistenceMixin:
    """Mixin providing Redis-backed registration persistence and recovery."""

    _project_graphs: ProjectGraphMap = {}
    _project_configs: TenantConfigMap = {}
    _project_tools: ProjectToolMap = {}
    _project_router_callbacks: RouterCallbackMap = {}

    if TYPE_CHECKING:

        def _deregister_project(self, project_id: str) -> list[str]: ...
        def _register_graph(
            self,
            project_id: str,
            graph_config: GraphEntry,
            *,
            available_tools: set[str] | None = None,
        ) -> str: ...

    async def _get_redis(self):
        """Get async Redis client from Router config.

        Returns None when Redis is not configured. Checks the platform-level
        ``redis.enabled`` + ``redis.url`` from SharedConfig.
        """
        try:
            config = get_core_config()

            if not config.redis.enabled or not config.redis.url:
                return None

            import redis.asyncio as aioredis

            return aioredis.from_url(
                config.redis.url,
                decode_responses=True,
                socket_connect_timeout=3,
                socket_timeout=3,
            )
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Redis not available for persistence: %s", e)
            return None

    async def _persist_registration(self, project_id: str, payload: dict[str, object]) -> None:
        """Save registration payload to Redis for restart recovery."""
        r = await self._get_redis()
        if not r:
            return
        try:
            key = f"{_REDIS_PREFIX}:{project_id}"
            await r.set(key, json.dumps(payload, default=str))
            logger.debug("Persisted registration for '%s' to Redis", project_id)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to persist registration to Redis: %s", e)
        finally:
            await r.aclose()

    async def _remove_persisted_registration(self, project_id: str):
        """Remove persisted registration (and associated hash) from Redis."""
        r = await self._get_redis()
        if not r:
            return
        try:
            deleted = await r.delete(
                f"{_REDIS_PREFIX}:{project_id}",
                f"{_REDIS_PREFIX}:{project_id}:hash",
            )
            logger.debug(
                "Removed persisted registration for '%s' (deleted=%s)", project_id, deleted
            )
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to remove registration from Redis: %s", e)
        finally:
            await r.aclose()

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
        """Check if the given manifest hash matches the one stored in Redis."""
        if not current_hash:
            return False

        r = await self._get_redis()
        if not r:
            return False
        try:
            stored_hash = await r.get(f"{_REDIS_PREFIX}:{project_id}:hash")
            return stored_hash == current_hash
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to check manifest hash in Redis: %s", e)
            return False
        finally:
            await r.aclose()

    async def _save_manifest_hash(self, project_id: str, new_hash: str) -> None:
        """Save the new manifest hash to Redis."""
        if not new_hash:
            return

        r = await self._get_redis()
        if not r:
            return
        try:
            await r.set(f"{_REDIS_PREFIX}:{project_id}:hash", new_hash)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.warning("Failed to save manifest hash to Redis: %s", e)
        finally:
            await r.aclose()

    async def restore_registrations(self):
        """Restore all project registrations from Redis.

        Called once during server startup to recover state after restart.
        """
        r = await self._get_redis()
        if not r:
            logger.warning("Redis not available — no registrations to restore")
            return

        try:
            keys = []
            async for key in r.scan_iter(f"{_REDIS_PREFIX}:*"):
                keys.append(key)

            if not keys:
                logger.debug("No persisted registrations found in Redis")
                return

            logger.info("Restoring %d project registration(s) from Redis...", len(keys))

            for key in keys:
                if key.endswith(":hash"):
                    continue
                project_id = key.split(":", 2)[-1]
                try:
                    raw = await r.get(key)
                    if not raw:
                        continue
                    payload = json.loads(raw)
                    project_id = payload.get("project_id")
                    if not project_id:
                        logger.warning("Persisted payload missing 'project_id', skipping.")
                        continue
                    # Deregister previous (idempotent)
                    if project_id in self._project_tools:
                        self._deregister_project(project_id)

                    # Rebuild federated tool names from generated bundle entries.
                    registered_tools: set[str] = {
                        str(tool.get("name"))
                        for tool in payload.get("tools", [])
                        if isinstance(tool, dict) and tool.get("name")
                    }

                    # Re-register graph map (v1alpha6)
                    graph_name = None
                    graph_map = payload.get("graph") or {}
                    if isinstance(graph_map, dict) and graph_map:
                        registered_graph_map: dict[str, str] = {}
                        callbacks_map: dict[str, list[str]] = {}

                        for graph_key, raw_entry in graph_map.items():
                            entry = GraphEntry.model_validate(raw_entry)
                            _validate_graph_key_field_consistency(graph_key, "id", entry.id)
                            _validate_graph_key_field_consistency(graph_key, "name", entry.name)
                            if entry.id is None:
                                entry = entry.model_copy(update={"id": graph_key})
                            entry = entry.model_copy(update={"name": graph_key})
                            g_name = self._register_graph(
                                project_id,
                                entry,
                                available_tools=set(registered_tools),
                            )
                            registered_graph_map[graph_key] = g_name
                            if entry.router_callbacks:
                                callbacks_map[graph_key] = list(entry.router_callbacks)

                        default_graph_id = payload.get("default_graph")
                        if default_graph_id and default_graph_id in registered_graph_map:
                            # Explicit default_graph declared in manifest
                            registered_graph_map["default"] = registered_graph_map[default_graph_id]
                        elif len(registered_graph_map) == 1:
                            # Single-graph manifest: implicitly the default
                            registered_graph_map["default"] = next(
                                iter(registered_graph_map.values())
                            )

                        self._project_graphs[project_id] = registered_graph_map
                        self._project_router_callbacks[project_id] = callbacks_map
                        graph_name = registered_graph_map.get("default")

                        if project_id not in self._project_configs:
                            self._project_configs[project_id] = {}
                        self._project_configs[project_id]["policy"] = payload.get("policy", {})
                        self._project_configs[project_id]["tools"] = sorted(registered_tools)
                        self._project_configs[project_id]["services"] = payload.get("services", {})
                        self._project_configs[project_id]["graph"] = graph_map

                        # Persist nodes (with prompt_version hashes) for runtime resolution
                        all_nodes = []
                        for _gk, raw_entry in graph_map.items():
                            entry_nodes = raw_entry.get("nodes") or []
                            all_nodes.extend(entry_nodes)
                        if all_nodes:
                            self._project_configs[project_id]["nodes"] = all_nodes

                    self._project_tools[project_id] = sorted(registered_tools)

                    logger.debug(
                        "Restored project '%s': %d tools, graph=%s",
                        project_id,
                        len(self._project_tools[project_id]),
                        graph_name or "none",
                    )
                except Exception as e:  # graceful-degrade: Redis optional, continue without
                    restore_error = self._to_restore_error(project_id, e)
                    logger.warning(
                        "Skipped restoring project '%s' and deleted stale Redis record (%s): %s",
                        project_id,
                        restore_error.code,
                        restore_error.message,
                    )
                    # Auto-delete invalid/outdated registrations
                    await self._remove_persisted_registration(project_id)
        except Exception as e:  # graceful-degrade: Redis optional, continue without
            logger.error("Failed to scan Redis for registrations: %s", e)
        finally:
            await r.aclose()


__all__ = ["PersistenceMixin"]
