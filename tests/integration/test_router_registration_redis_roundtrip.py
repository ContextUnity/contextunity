"""Live Redis registration persistence, projection, and recovery."""

from __future__ import annotations

import pytest
from contextunity.core.types import is_json_dict
from contextunity.router.service.registration_projection import (
    registered_project_config_from_persisted,
)

from tests.integration.router_registration_redis_support import LiveRegistrationStore

pytest_plugins = ("tests.integration.router_registration_redis_support",)
pytestmark = [pytest.mark.integration, pytest.mark.integration_live]

_PROJECT_ID = "sample_project-platform"
_FOREIGN_PROJECT_ID = "foreign:project"
_TENANTS = ("clinical-tenant-a", "clinical-tenant-b")
_MANIFEST_HASH = "sha256:deadbeef"


def _sample_registration_payload(project_id: str = _PROJECT_ID) -> dict[str, object]:
    return {
        "project_id": project_id,
        "allowed_tenants": list(_TENANTS),
        "default_graph": "analytics",
        "policy": {"models": {"llm": {"default": "openai/gpt-5-mini"}}},
        "observability": {"tracing": {"transport": "disabled"}},
        "services": {"router": {"enabled": True}, "brain": {"enabled": True}},
        "graph": {
            "analytics": {
                "nodes": [
                    {"name": "planner", "type": "llm", "model": "openai/gpt-5-mini", "pii_masking": True},
                    {"name": "executor", "type": "tool", "tool_binding": "federated:medical_sql"},
                ],
                "edges": [
                    {"from_node": "__start__", "to_node": "planner"},
                    {"from_node": "planner", "to_node": "executor"},
                ],
            }
        },
    }


@pytest.mark.asyncio
async def test_live_registration_redis_payload_round_trip(live_registration_store: LiveRegistrationStore) -> None:
    store = live_registration_store.store
    await store.persist(_PROJECT_ID, _sample_registration_payload())
    loaded = await store.load_payload(store.project_key(_PROJECT_ID))
    assert loaded is not None
    assert loaded.get("project_id") == _PROJECT_ID
    assert loaded.get("allowed_tenants") == list(_TENANTS)
    assert is_json_dict(loaded.get("graph"))


@pytest.mark.asyncio
async def test_live_registration_redis_hash_sidecar(live_registration_store: LiveRegistrationStore) -> None:
    store = live_registration_store.store
    await store.persist(_PROJECT_ID, _sample_registration_payload())
    await store.write_hash(_PROJECT_ID, _MANIFEST_HASH)
    loaded = await store.load_payload(store.project_key(_PROJECT_ID))
    assert loaded is not None
    assert await store.read_hash(_PROJECT_ID) == _MANIFEST_HASH
    assert "__registration_hash" not in loaded


@pytest.mark.asyncio
async def test_live_atomic_registration_store_writes_bundle_and_hash_together(
    live_registration_store: LiveRegistrationStore,
) -> None:
    store = live_registration_store.store
    await store.persist_registration_atomic(_PROJECT_ID, _sample_registration_payload(), manifest_hash=_MANIFEST_HASH)
    loaded = await store.load_payload(store.project_key(_PROJECT_ID))
    assert loaded is not None
    assert loaded.get("project_id") == _PROJECT_ID
    assert await store.read_hash(_PROJECT_ID) == _MANIFEST_HASH


@pytest.mark.asyncio
async def test_live_registration_projection_preserves_tenants_distinct_from_project(
    live_registration_store: LiveRegistrationStore,
) -> None:
    store = live_registration_store.store
    await store.persist(_PROJECT_ID, _sample_registration_payload())
    loaded = await store.load_payload(store.project_key(_PROJECT_ID))
    assert loaded is not None
    graph_map = loaded.get("graph")
    assert is_json_dict(graph_map)
    config = registered_project_config_from_persisted(dict(loaded), graph_map)
    assert config.get("project_id") == _PROJECT_ID
    allowed_tenants = config.get("allowed_tenants")
    assert isinstance(allowed_tenants, list)
    assert allowed_tenants == list(_TENANTS)
    assert all(tenant != _PROJECT_ID for tenant in allowed_tenants)
    nodes = config.get("nodes")
    assert isinstance(nodes, list)
    assert {node.get("name") for node in nodes} == {"planner", "executor"}


@pytest.mark.asyncio
async def test_live_registration_scan_excludes_sidecars_and_foreign_keys(
    live_registration_store: LiveRegistrationStore,
) -> None:
    client = live_registration_store.client
    store = live_registration_store.store
    await store.persist(_PROJECT_ID, _sample_registration_payload())
    await store.write_hash(_PROJECT_ID, _MANIFEST_HASH)
    await client.set(f"{store.project_key(_PROJECT_ID)}:sidecar", "obsolete")
    await client.set(store.project_key(_FOREIGN_PROJECT_ID), "{}")
    assert await store.list_registration_keys() == [store.project_key(_PROJECT_ID)]
