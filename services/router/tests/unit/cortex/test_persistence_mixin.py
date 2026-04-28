import json

import pytest

from contextunity.router.service.mixins.persistence import PersistenceMixin


class _FakeRedis:
    def __init__(self, data: dict[str, str]) -> None:
        self.data = data
        self.deleted_calls: list[tuple[str, ...]] = []

    async def scan_iter(self, pattern: str):
        for key in list(self.data.keys()):
            if key.startswith("router:registrations:"):
                yield key

    async def get(self, key: str):
        return self.data.get(key)

    async def delete(self, *keys: str):
        self.deleted_calls.append(keys)
        deleted = 0
        for key in keys:
            if key in self.data:
                deleted += 1
                del self.data[key]
        return deleted

    async def aclose(self):
        return None


class _PersistenceHarness(PersistenceMixin):
    def __init__(self, redis_client: _FakeRedis) -> None:
        self._redis = redis_client
        self._project_tools = {}
        self._project_graphs = {}
        self._project_router_callbacks = {}
        self._project_configs = {}
        self.register_calls: list[tuple[str, str]] = []

    async def _get_redis(self):
        return self._redis

    def _deregister_project(self, project_id: str):
        return []

    def _register_graph(self, project_id: str, graph_config, **kwargs):
        self.register_calls.append((project_id, graph_config.name))
        return f"project:{project_id}:{graph_config.name}"


@pytest.mark.asyncio
async def test_restore_skips_hash_keys():
    payload = {
        "project_id": "nszu",
        "default_graph": "main",
        "graph": {"main": {"template": "yaml:retrieval_augmented"}},
        "policy": {},
    }
    redis = _FakeRedis(
        {
            "router:registrations:nszu": json.dumps(payload),
            "router:registrations:nszu:hash": "abc123",
        }
    )
    mixin = _PersistenceHarness(redis)

    await mixin.restore_registrations()

    assert mixin.register_calls == [("nszu", "main")]
    assert redis.deleted_calls == []


@pytest.mark.asyncio
async def test_restore_deletes_stale_record_with_hash_and_logs_code(caplog):
    payload = {
        "project_id": "nszu",
        "default_graph": "main",
        # Old/invalid shape: GraphEntry expects dict, not raw string.
        "graph": {"main": ""},
        "policy": {},
    }
    redis = _FakeRedis(
        {
            "router:registrations:nszu": json.dumps(payload),
            "router:registrations:nszu:hash": "stalehash",
        }
    )
    mixin = _PersistenceHarness(redis)

    with caplog.at_level("WARNING"):
        await mixin.restore_registrations()

    assert redis.deleted_calls == [("router:registrations:nszu", "router:registrations:nszu:hash")]
    assert "CONFIGURATION_ERROR" in caplog.text
    assert "Invalid persisted registration payload for project 'nszu'" in caplog.text
