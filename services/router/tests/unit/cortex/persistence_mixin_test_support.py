from __future__ import annotations

import os
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from uuid import uuid4

import pytest_asyncio

from contextunity.router.service.graph_registration import (
    deregister_project_graphs,
    register_graph_for_project,
)
from contextunity.router.service.mixins.persistence import (
    PersistenceMixin,
    ProjectConfigMap,
    ProjectGraphMap,
    ProjectToolMap,
    RouterCallbackMap,
)
from contextunity.router.service.payloads import GraphEntry
from contextunity.router.service.registration_redis import (
    AsyncRegistrationRedisClient,
    RegistrationRedisStore,
)


@dataclass(frozen=True)
class LiveRegistrationStore:
    """Uniquely prefixed production registration store for live Redis tests."""

    client: AsyncRegistrationRedisClient
    store: RegistrationRedisStore


@pytest_asyncio.fixture
async def live_registration_store() -> AsyncIterator[LiveRegistrationStore]:
    """Require a real Redis service through the production transaction client."""
    client = AsyncRegistrationRedisClient(
        os.environ.get("CU_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
    )
    prefix = f"test:registration:{uuid4()}"
    store = RegistrationRedisStore(client, prefix=prefix)
    probe_key = f"{prefix}:probe"
    await client.set(probe_key, "ready")
    assert await client.get(probe_key) == "ready"
    await client.delete(probe_key)
    try:
        yield LiveRegistrationStore(client=client, store=store)
    finally:
        await client.delete(
            store.project_key("sample_project-platform"),
            f"{store.project_key('sample_project-platform')}:hash",
            f"{store.project_key('sample_project-platform')}:sidecar",
            store.project_key("foreign:project"),
        )
        await store.close()


class FakeRedisBackend:
    def __init__(self, data: dict[str, str]) -> None:
        self.data = data
        self.deleted_calls: list[tuple[str, ...]] = []

    async def set(self, key: str, value: str) -> None:
        self.data[key] = value

    async def set_many(self, mapping: dict[str, str]) -> None:
        self.data.update(mapping)

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def delete(self, *keys: str) -> int:
        self.deleted_calls.append(keys)
        deleted = 0
        for key in keys:
            if key in self.data:
                deleted += 1
                del self.data[key]
        return deleted

    async def scan_iter(self, match: str) -> AsyncIterator[str]:
        prefix = match.removesuffix("*")
        for key in list(self.data):
            if key.startswith(prefix):
                yield key

    async def aclose(self) -> None:
        return None


@dataclass
class PersistenceHarnessState:
    backend: FakeRedisBackend
    project_tools: ProjectToolMap = field(default_factory=dict)
    project_graphs: ProjectGraphMap = field(default_factory=dict)
    project_router_callbacks: RouterCallbackMap = field(default_factory=dict)
    project_configs: ProjectConfigMap = field(default_factory=dict)
    register_calls: list[tuple[str, str]] = field(default_factory=list)
    fail_on_registration: tuple[str, str] | None = None
    use_global_registration: bool = False


_STATES: dict[int, PersistenceHarnessState] = {}
_PROJECT_TOOLS: ProjectToolMap = {}
_PROJECT_GRAPHS: ProjectGraphMap = {}
_PROJECT_ROUTER_CALLBACKS: RouterCallbackMap = {}
_PROJECT_CONFIGS: ProjectConfigMap = {}


def harness_state(harness: PersistenceHarness) -> PersistenceHarnessState:
    return _STATES[id(harness)]


class PersistenceHarness(PersistenceMixin):
    """Typed adapter exposing the mixin's composed registration seam."""

    def __init__(self, backend: FakeRedisBackend) -> None:
        _PROJECT_TOOLS.clear()
        _PROJECT_GRAPHS.clear()
        _PROJECT_ROUTER_CALLBACKS.clear()
        _PROJECT_CONFIGS.clear()
        _STATES[id(self)] = PersistenceHarnessState(
            backend=backend,
            project_tools=_PROJECT_TOOLS,
            project_graphs=_PROJECT_GRAPHS,
            project_router_callbacks=_PROJECT_ROUTER_CALLBACKS,
            project_configs=_PROJECT_CONFIGS,
        )

    _project_tools: ProjectToolMap = _PROJECT_TOOLS
    _project_graphs: ProjectGraphMap = _PROJECT_GRAPHS
    _project_router_callbacks: RouterCallbackMap = _PROJECT_ROUTER_CALLBACKS
    _project_configs: ProjectConfigMap = _PROJECT_CONFIGS

    async def _open_registration_store(self) -> RegistrationRedisStore:
        return RegistrationRedisStore(harness_state(self).backend)

    def _deregister_project(self, project_id: str) -> list[str]:
        state = harness_state(self)
        if state.use_global_registration:
            return deregister_project_graphs(
                project_tools=state.project_tools,
                project_graphs=state.project_graphs,
                project_router_callbacks=state.project_router_callbacks,
                project_configs=state.project_configs,
                project_id=project_id,
            )
        state.project_tools.pop(project_id, None)
        state.project_graphs.pop(project_id, None)
        state.project_router_callbacks.pop(project_id, None)
        state.project_configs.pop(project_id, None)
        return []

    def _register_graph(
        self,
        project_id: str,
        graph_config: GraphEntry,
        *,
        available_tools: set[str] | None = None,
    ) -> str:
        state = harness_state(self)
        if graph_config.name is None:
            raise ValueError("restored graph requires a name")
        state.register_calls.append((project_id, graph_config.name))
        if state.use_global_registration:
            graph_name = register_graph_for_project(
                project_id,
                graph_config,
                available_tools=available_tools,
            )
        else:
            graph_name = f"project:{project_id}:{graph_config.name}"
        if state.fail_on_registration == (project_id, graph_config.name):
            raise RuntimeError("graph compiler failed after registration")
        return graph_name
