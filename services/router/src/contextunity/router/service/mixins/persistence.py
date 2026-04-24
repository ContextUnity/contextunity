"""Persistence mixin — Redis-backed registration recovery."""

from __future__ import annotations

import json

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError, ContextUnityError

from contextunity.router.core import get_core_config
from contextunity.router.service.payloads import GraphConfig, GraphEntry

logger = get_contextunit_logger(__name__)

# Redis key prefix for persisted registrations
_REDIS_PREFIX = "router:registrations"


def _parse_binding(binding: str) -> tuple[str, str]:
    value = binding.strip()
    if value.startswith("federated:"):
        return "federated", value[len("federated:") :]
    if value.startswith("platform:"):
        return "platform", value[len("platform:") :]
    return "", value


def _collect_federated_tools_from_nodes(nodes: list[dict[str, object]] | None) -> set[str]:
    tool_names: set[str] = set()
    for node in nodes or []:
        binding = node.get("tool_binding")
        if isinstance(binding, list):
            items = [item for item in binding if isinstance(item, str)]
        elif isinstance(binding, str):
            items = [binding]
        else:
            items = []
        for item in items:
            kind, tool_name = _parse_binding(item)
            if kind == "federated" and tool_name:
                tool_names.add(tool_name)
    return tool_names


class PersistenceMixin:
    """Mixin providing Redis-backed registration persistence and recovery."""

    async def _get_redis(self):
        """Get async Redis client from Router config."""
        try:
            import redis.asyncio as aioredis

            config = get_core_config()
            url = config.redis.url
            return aioredis.from_url(url, decode_responses=True)
        except Exception as e:
            logger.warning("Redis not available for persistence: %s", e)
            return None

    async def _persist_registration(self, project_id: str, payload: dict):
        """Save registration payload to Redis for restart recovery."""
        r = await self._get_redis()
        if not r:
            return
        try:
            key = f"{_REDIS_PREFIX}:{project_id}"
            await r.set(key, json.dumps(payload, default=str))
            logger.debug("Persisted registration for '%s' to Redis", project_id)
        except Exception as e:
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
        except Exception as e:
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
        except Exception as e:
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
        except Exception as e:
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

                    # Rebuild federated tool names from graph declaration.
                    registered_tools: set[str] = set()

                    # Re-register graph map (v1alpha4)
                    graph_name = None
                    graph_map = payload.get("graph") or {}
                    if isinstance(graph_map, dict) and graph_map:
                        registered_graph_map: dict[str, str] = {}
                        callbacks_map: dict[str, list[str]] = {}

                        for graph_key, raw_entry in graph_map.items():
                            entry = GraphEntry.model_validate(raw_entry)
                            graph_config = GraphConfig(
                                name=graph_key,
                                template=entry.template,
                                overrides=entry.overrides.copy() if entry.overrides else None,
                                config=entry.config,
                                nodes=entry.nodes,
                                edges=entry.edges,
                            )
                            g_name = self._register_graph(project_id, graph_config)
                            registered_graph_map[graph_key] = g_name
                            registered_tools.update(
                                _collect_federated_tools_from_nodes(entry.nodes)
                            )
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
                except Exception as e:
                    restore_error = self._to_restore_error(project_id, e)
                    logger.warning(
                        "Skipped restoring project '%s' and deleted stale Redis record (%s): %s",
                        project_id,
                        restore_error.code,
                        restore_error.message,
                    )
                    # Auto-delete invalid/outdated registrations
                    await self._remove_persisted_registration(project_id)
        except Exception as e:
            logger.error("Failed to scan Redis for registrations: %s", e)
        finally:
            await r.aclose()


__all__ = ["PersistenceMixin"]
