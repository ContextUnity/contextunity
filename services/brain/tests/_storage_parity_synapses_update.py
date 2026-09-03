"""Bounded SynapsesParityMixin2 storage parity cases."""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable
from typing import Protocol, TypeVar

from services.brain.tests._storage_parity_support import (
    OTHER_TENANT,
    TENANT,
    JsonDict,
    SqliteBrainStore,
)


def as_float(value: object) -> float:
    from contextunity.core.narrowing import as_float as narrow_float

    return narrow_float(value)


def as_json_dict(value: object) -> JsonDict:
    from contextunity.core.narrowing import as_json_dict as narrow_json_dict

    return narrow_json_dict(value)


def as_str(value: object) -> str:
    from contextunity.core.narrowing import as_str as narrow_str

    return narrow_str(value)


Result = TypeVar("Result")


class RunSync(Protocol):
    def __call__(self, awaitable: Awaitable[Result]) -> Result: ...


class SynapsesParityMixin2:
    """BrainSynapse: record → query → update_q, over the canonical `synapses` table."""

    def test_query_respects_limit(self, sqlite_store: SqliteBrainStore, run: RunSync) -> None:
        for _ in range(5):
            run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0, limit=2))
        assert len(results) == 2

    def test_update_q_partial_update_preserves_other_fields(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.5, q_hypothesis=0.5
            )
        )
        updated = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.9,
            )
        )
        assert updated is not None
        assert updated["q_action"] == 0.9
        assert updated["q_hypothesis"] == 0.5  # untouched

    def test_update_q_recomputes_composite(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        from contextunity.brain.reward_constants import q_composite

        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))
        updated = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.9,
                q_hypothesis=0.8,
                q_relevance=0.7,
            )
        )
        assert updated is not None
        assert updated["q_composite"] == q_composite(0.9, 0.8, 0.7)

    def test_update_q_clamps_new_values(self, sqlite_store: SqliteBrainStore, run: RunSync) -> None:
        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))
        updated = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT, synapse_id=as_str(recorded["id"]), q_action=5.0
            )
        )
        assert updated is not None
        assert updated["q_action"] == 1.0

    def test_update_q_wrong_tenant_returns_none(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))
        result = run(
            sqlite_store.update_synapse_q(
                tenant_id=OTHER_TENANT, synapse_id=as_str(recorded["id"]), q_action=0.9
            )
        )
        assert result is None

    def test_update_q_unknown_id_returns_none(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        result = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT, synapse_id="00000000-0000-0000-0000-000000000000"
            )
        )
        assert result is None

    def test_update_q_merges_metadata_patch(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", metadata={"existing": "keep"}
            )
        )
        _ = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                metadata_patch={"reviewed_by": "admin"},
            )
        )
        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        assert results[0]["metadata"] == {"existing": "keep", "reviewed_by": "admin"}

    def test_update_q_fault_class_and_status(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))
        _ = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                fault_class="agent_fault",
                status="contradicted",
            )
        )
        results = run(
            sqlite_store.query_synapses(tenant_id=TENANT, status="contradicted", min_q=0.0)
        )
        assert len(results) == 1
        assert results[0]["fault_class"] == "agent_fault"

    def test_reward_policy_composes_with_update_synapse_q(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        """End-to-end proof that reward_policy's pure functions and
        update_synapse_q's storage contract actually compose — the intended
        usage pattern for a future Router-side caller, exercised now even
        though no live caller exists yet. Also proves that update provenance
        (who/why a Q-value changed) can be recorded in metadata."""
        from contextunity.brain.reward_policy import (
            apply_node_execution_reward,
            is_trainable_tenant,
        )

        assert is_trainable_tenant(TENANT)  # ordinary tenant — safe to train from

        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="agent-1", action_type="tool_call", node_role="worker"
            )
        )
        current_q: dict[str, float] = {
            "q_action": as_float(recorded["q_action"]),
            "q_hypothesis": as_float(recorded["q_hypothesis"]),
            "q_relevance": as_float(recorded["q_relevance"]),
        }

        new_q = apply_node_execution_reward(node_role="worker", current_q=current_q, success=True)
        assert new_q == {"q_action": 0.505}

        updated = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=as_float(new_q["q_action"]),
                metadata_patch={"reward_source": "node_execution", "reward_success": True},
                idempotency_key="node-exec-run-1",
            )
        )
        assert updated is not None
        assert updated["q_action"] == 0.505

        results = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))
        metadata = as_json_dict(results[0]["metadata"])
        assert metadata["reward_source"] == "node_execution"
        assert metadata["reward_success"] is True

    def test_decay_disabled_by_default(self, sqlite_store: SqliteBrainStore, run: RunSync) -> None:
        import pytest

        from contextunity.brain.core.exceptions import SynapseDecayDisabledError

        with pytest.raises(SynapseDecayDisabledError):
            run(sqlite_store.decay_synapses(tenant_id=TENANT))

    def test_update_q_idempotency_key_applies_once_on_replay(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        """Same update twice with the same event id applies once — replaying
        must not double-apply the Q change."""
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.5
            )
        )

        first = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.9,
                idempotency_key="event-1",
            )
        )
        assert first is not None
        assert first["q_action"] == 0.9

        replay = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.1,
                idempotency_key="event-1",
            )
        )
        assert replay is not None
        assert replay["q_action"] == 0.9  # unchanged — the 0.1 in the replay never applied

    def test_update_q_idempotency_key_is_atomic_across_connections(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(
            sqlite_store.record_synapse(
                tenant_id=TENANT, agent_id="a", action_type="x", q_action=0.5
            )
        )
        rendezvous = threading.Barrier(2)
        results: list[JsonDict | None] = []
        failures: list[BaseException] = []

        update_result: Callable[[float], None]

        def update(q_action: float) -> None:
            try:
                _ = rendezvous.wait(timeout=0.25)
                results.append(
                    asyncio.run(
                        sqlite_store.update_synapse_q(
                            tenant_id=TENANT,
                            synapse_id=as_str(recorded["id"]),
                            q_action=q_action,
                            idempotency_key="concurrent-event",
                        )
                    )
                )
            except BaseException as error:
                failures.append(error)

        update_result = update

        deadline_seconds = 0.25
        threads = [threading.Thread(target=update_result, args=(value,)) for value in (0.9, 0.1)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=deadline_seconds)

        assert not failures
        assert all(not thread.is_alive() for thread in threads)
        assert len(results) == 2
        final = run(sqlite_store.query_synapses(tenant_id=TENANT, min_q=0.0))[0]
        assert {as_float(result["q_action"]) for result in results if result is not None} == {
            as_float(final["q_action"])
        }

    def test_update_q_different_idempotency_keys_both_apply(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))

        run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.6,
                idempotency_key="event-1",
            )
        )
        second = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id=as_str(recorded["id"]),
                q_action=0.7,
                idempotency_key="event-2",
            )
        )
        assert second is not None
        assert second["q_action"] == 0.7

    def test_update_q_without_idempotency_key_always_applies(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        recorded = run(sqlite_store.record_synapse(tenant_id=TENANT, agent_id="a", action_type="x"))

        run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT, synapse_id=as_str(recorded["id"]), q_action=0.6
            )
        )
        second = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT, synapse_id=as_str(recorded["id"]), q_action=0.7
            )
        )
        assert second is not None
        assert second["q_action"] == 0.7

    def test_update_q_unknown_id_with_idempotency_key_returns_none(
        self, sqlite_store: SqliteBrainStore, run: RunSync
    ) -> None:
        result = run(
            sqlite_store.update_synapse_q(
                tenant_id=TENANT,
                synapse_id="00000000-0000-0000-0000-000000000000",
                q_action=0.9,
                idempotency_key="event-1",
            )
        )
        assert result is None
