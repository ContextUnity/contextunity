from __future__ import annotations

import json

import pytest
from unit.cortex.persistence_mixin_test_support import (
    FakeRedisBackend,
    PersistenceHarness,
    harness_state,
)

from contextunity.router.core.registry import graph_registry
from contextunity.router.service.graph_registration import register_graph_for_project
from contextunity.router.service.payloads import GraphEntry
from contextunity.router.service.registration_redis import RegistrationRedisStore


def registration_payload(
    project_id: str,
    graph: object = None,
    default_graph: str | None = "main",
) -> dict[str, object]:
    payload: dict[str, object] = {
        "project_id": project_id,
        "allowed_tenants": [project_id],
        "graph": graph if graph is not None else {"main": {"builtin": "dispatcher"}},
        "policy": {},
    }
    if default_graph is not None:
        payload["default_graph"] = default_graph
    return payload


def persisted_backend(*payloads: dict[str, object]) -> FakeRedisBackend:
    return FakeRedisBackend(
        {
            f"router:registrations:{payload['project_id']}": json.dumps(payload)
            for payload in payloads
        }
    )


@pytest.mark.asyncio
async def test_startup_restore_ignores_hash_sidecar_and_restores_bundle() -> None:
    project_id = "startup-hash"
    backend = persisted_backend(registration_payload(project_id))
    backend.data[f"router:registrations:{project_id}:hash"] = "sha256:current"
    harness = PersistenceHarness(backend)

    await harness.restore_registrations()

    state = harness_state(harness)
    assert state.register_calls == [(project_id, "main")]
    assert state.project_graphs[project_id]["default"] == f"project:{project_id}:main"
    assert backend.deleted_calls == []


@pytest.mark.asyncio
async def test_manifest_hash_sidecar_identity_is_preserved_by_registration_store() -> None:
    project_id = "hash-identity"
    backend = FakeRedisBackend({f"router:registrations:{project_id}:hash": "sidecar"})

    assert await RegistrationRedisStore(backend).read_hash(project_id) == "sidecar"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("graph", "default_graph"),
    [
        ("invalid-graph", "main"),
        ({"first": {"builtin": "dispatcher"}, "second": {"builtin": "dispatcher"}}, None),
        ({"first": {"builtin": "dispatcher"}, "second": "invalid-entry"}, "first"),
    ],
    ids=["malformed", "defaultless", "invalid-second"],
)
async def test_restore_prevalidates_payload_before_replacing_existing_project(
    graph: object,
    default_graph: str | None,
) -> None:
    project_id = "prevalidation"
    backend = persisted_backend(registration_payload(project_id))
    harness = PersistenceHarness(backend)
    state = harness_state(harness)
    await harness.restore_registrations()
    existing_graphs = dict(state.project_graphs[project_id])
    existing_config = state.project_configs[project_id]
    backend.data[f"router:registrations:{project_id}"] = json.dumps(
        registration_payload(project_id, graph, default_graph)
    )

    await harness.restore_registrations()

    assert state.project_graphs[project_id] == existing_graphs
    assert state.project_configs[project_id] == existing_config
    assert backend.deleted_calls == [
        (f"router:registrations:{project_id}", f"router:registrations:{project_id}:hash")
    ]


@pytest.mark.asyncio
async def test_restore_invalid_bundle_cleans_live_store_and_continues_to_next_project() -> None:
    invalid_id = "invalid-before-valid"
    valid_id = "valid-after-invalid"
    backend = persisted_backend(
        registration_payload(invalid_id, {"main": "invalid-entry"}),
        registration_payload(valid_id),
    )
    harness = PersistenceHarness(backend)

    await harness.restore_registrations()

    state = harness_state(harness)
    assert invalid_id not in state.project_configs
    assert valid_id in state.project_configs
    assert (
        await RegistrationRedisStore(backend).load_payload(f"router:registrations:{invalid_id}")
        is None
    )
    assert state.project_graphs[valid_id]["default"] == f"project:{valid_id}:main"


@pytest.mark.asyncio
async def test_restore_rejects_key_payload_project_mismatch_without_mutating_either_project() -> (
    None
):
    key_project = "key-project"
    payload_project = "payload-project"
    backend = FakeRedisBackend(
        {
            f"router:registrations:{key_project}": json.dumps(
                registration_payload(payload_project)
            ),
            f"router:registrations:{key_project}:hash": "mismatch",
        }
    )
    harness = PersistenceHarness(backend)
    state = harness_state(harness)
    state.project_graphs[key_project] = {"default": "key-existing"}
    state.project_graphs[payload_project] = {"default": "payload-existing"}

    await harness.restore_registrations()

    assert state.project_graphs[key_project] == {"default": "key-existing"}
    assert state.project_graphs[payload_project] == {"default": "payload-existing"}
    assert (
        await RegistrationRedisStore(backend).load_payload(f"router:registrations:{key_project}")
        is None
    )
    assert await RegistrationRedisStore(backend).read_hash(key_project) is None


@pytest.mark.asyncio
async def test_restore_rolls_back_global_registration_after_partial_compiler_failure() -> None:
    project_id = "partial-rollback"
    backend = persisted_backend(
        registration_payload(
            project_id,
            {"first": {"builtin": "dispatcher"}, "second": {"builtin": "dispatcher"}},
            "first",
        )
    )
    harness = PersistenceHarness(backend)
    state = harness_state(harness)
    state.use_global_registration = True
    state.fail_on_registration = (project_id, "second")
    old_graph = register_graph_for_project(
        project_id,
        GraphEntry.model_validate({"id": "old", "name": "old", "builtin": "dispatcher"}),
    )
    state.project_graphs[project_id] = {"default": old_graph}
    registry_before = graph_registry.list_keys()
    try:
        await harness.restore_registrations()
        assert graph_registry.list_keys() == [name for name in registry_before if name != old_graph]
        assert project_id not in state.project_graphs
        assert project_id not in state.project_configs
        assert backend.deleted_calls == [
            (f"router:registrations:{project_id}", f"router:registrations:{project_id}:hash")
        ]
    finally:
        for graph_name in graph_registry.list_keys():
            if graph_name.startswith(f"project:{project_id}:"):
                graph_registry.unregister(graph_name)


@pytest.mark.asyncio
async def test_valid_restore_replaces_prior_project_registration() -> None:
    project_id = "replacement"
    backend = persisted_backend(
        registration_payload(project_id, {"old": {"builtin": "dispatcher"}}, "old")
    )
    harness = PersistenceHarness(backend)
    state = harness_state(harness)
    await harness.restore_registrations()
    previous_config = state.project_configs[project_id]
    backend.data[f"router:registrations:{project_id}"] = json.dumps(
        registration_payload(project_id)
    )

    await harness.restore_registrations()

    assert state.project_graphs[project_id] == {
        "main": f"project:{project_id}:main",
        "default": f"project:{project_id}:main",
    }
    assert state.project_configs[project_id] != previous_config
    assert state.project_tools[project_id] == []


pytestmark = pytest.mark.ordinary
