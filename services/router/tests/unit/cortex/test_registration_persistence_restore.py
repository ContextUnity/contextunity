"""Composed persistence restore behavior with the Router fake Redis boundary."""

from __future__ import annotations

import pytest
from unit.cortex.persistence_mixin_test_support import (
    FakeRedisBackend,
    PersistenceHarness,
    harness_state,
)

from contextunity.router.modules.models.pricing import get_default_model
from contextunity.router.service.registration_redis import RegistrationRedisStore

_PROJECT_ID = "sample_project-platform"
_FOREIGN_PROJECT_ID = "foreign:project"
_TENANTS = ("clinical-tenant-a", "clinical-tenant-b")


def _sample_registration_payload(project_id: str = _PROJECT_ID) -> dict[str, object]:
    return {
        "project_id": project_id,
        "allowed_tenants": list(_TENANTS),
        "default_graph": "analytics",
        "policy": {"models": {"llm": {"default": get_default_model()}}},
        "observability": {"tracing": {"transport": "disabled"}},
        "services": {"router": {"enabled": True}, "brain": {"enabled": True}},
        "graph": {
            "analytics": {
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "model": get_default_model(),
                        "pii_masking": True,
                    },
                    {
                        "name": "executor",
                        "type": "tool",
                        "tool_binding": "federated:medical_sql",
                    },
                ],
                "edges": [
                    {"from_node": "__start__", "to_node": "planner"},
                    {"from_node": "planner", "to_node": "executor"},
                ],
            }
        },
    }


@pytest.mark.asyncio
async def test_public_persistence_restore_preserves_state_on_foreign_payload() -> None:
    """Restore keeps prior state and deletes a foreign replacement payload."""
    backend = FakeRedisBackend({})
    store = RegistrationRedisStore(backend)
    harness = PersistenceHarness(backend)
    await store.persist_registration_atomic(
        _PROJECT_ID, _sample_registration_payload(), manifest_hash="sha256:deadbeef"
    )
    await harness.restore_registrations()
    state = harness_state(harness)
    original_config = state.project_configs[_PROJECT_ID]
    original_graphs = dict(state.project_graphs[_PROJECT_ID])
    await store.persist(_PROJECT_ID, _sample_registration_payload(_FOREIGN_PROJECT_ID))
    await store.write_hash(_PROJECT_ID, "sha256:foreign-payload")
    await harness.restore_registrations()
    assert state.project_configs[_PROJECT_ID] == original_config
    assert state.project_graphs[_PROJECT_ID] == original_graphs
    assert await store.load_payload(store.project_key(_PROJECT_ID)) is None
    assert await store.read_hash(_PROJECT_ID) is None


pytestmark = pytest.mark.ordinary
