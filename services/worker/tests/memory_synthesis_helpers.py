"""Shared fakes for Memory Synthesis tests."""

from __future__ import annotations

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.memory_synthesis_runtime import reset_tenant_round_robin
from contextunity.worker.schemas import EpisodeDict


class FakeDlq:
    """In-memory DLQ-0 writer for synthesis tests."""

    def __init__(self) -> None:
        self.events: list[JsonDict] = []

    async def write(self, event: JsonDict) -> None:
        self.events.append(event)


class FakeBrain:
    """High-fidelity fake for the Brain SDK methods used by synthesis."""

    def __init__(
        self,
        episodes: list[EpisodeDict],
        *,
        fail_upsert: bool = False,
        fail_get: bool = False,
        fail_q: bool = False,
        fail_cleanup: bool = False,
        fail_prune: bool = False,
        episode_total: int | None = None,
        fail_stats: bool = False,
        fail_enqueue: bool = False,
        embedding_capability_status: str = "ready",
        enqueue_accepted: bool = True,
        enqueue_status: str = "pending",
    ) -> None:
        self.episodes = episodes
        self.fail_upsert = fail_upsert
        self.fail_get = fail_get
        self.fail_q = fail_q
        self.fail_cleanup = fail_cleanup
        self.fail_prune = fail_prune
        self.episode_total = len(episodes) if episode_total is None else episode_total
        self.fail_stats = fail_stats
        self.fail_enqueue = fail_enqueue
        self.embedding_capability_status = embedding_capability_status
        self.enqueue_accepted = enqueue_accepted
        self.enqueue_status = enqueue_status
        self.upserts: list[ContextUnitPayload] = []
        self.embedding_enqueues: list[ContextUnitPayload] = []
        self.q_updates: list[ContextUnitPayload] = []
        self.cleanup_episode_ids: list[str] = []
        self.prune_calls = 0
        self.get_calls: list[str] = []
        self.capability_calls: list[str] = []

    async def get_embedding_capability(self, *, tenant_id: str) -> ContextUnitPayload:
        self.capability_calls.append(tenant_id)
        if self.embedding_capability_status == "error":
            raise ConnectionError("embedding capability unavailable")
        return {
            "status": self.embedding_capability_status,
            "enabled": self.embedding_capability_status == "ready",
            "vector_backend_available": self.embedding_capability_status == "ready",
            "profile": "test-768",
            "dimension": 768,
        }

    async def get_episode_stats(self, *, tenant_id: str = "default") -> ContextUnitPayload:
        if self.fail_stats:
            raise ConnectionError("episode stats unavailable")
        return {"tenant_id": tenant_id, "total": self.episode_total}

    async def get_old_episodes(
        self, *, tenant_id: str, older_than_days: int = 30, limit: int = 100
    ) -> list[EpisodeDict]:
        self.get_calls.append(tenant_id)
        if self.fail_get:
            raise ConnectionError("brain unavailable")
        return self.episodes[:limit]

    async def upsert_cell(
        self,
        *,
        cell_kind: str,
        content: str,
        tenant_id: str | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        metadata: JsonDict | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str = "manual",
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: str = "tenant",
    ) -> ContextUnitPayload:
        if self.fail_upsert:
            raise ConnectionError("upsert failed")
        payload: ContextUnitPayload = {
            "cell_kind": cell_kind,
            "content": content,
            "tenant_id": tenant_id,
            "user_id": user_id,
            "metadata": metadata or {},
            "scope_path": scope_path,
            "content_hash": content_hash,
            "source_type": source_type,
            "source_ref": source_ref,
            "confidence": confidence,
            "visibility": visibility,
        }
        self.upserts.append(payload)
        return {"id": f"cell-{len(self.upserts)}", "content_hash": content_hash}

    async def enqueue_cell_embedding(self, *, tenant_id: str, cell_id: str, content_hash: str) -> ContextUnitPayload:
        payload: ContextUnitPayload = {
            "tenant_id": tenant_id,
            "cell_id": cell_id,
            "content_hash": content_hash,
        }
        self.embedding_enqueues.append(payload)
        if self.fail_enqueue:
            return {"accepted": False, "status": "rejected", "reason_code": "embedding_disabled"}
        return {
            "accepted": self.enqueue_accepted,
            "status": self.enqueue_status,
            "job_id": f"job-{cell_id}",
        }

    async def update_synapse_q(
        self,
        *,
        synapse_id: str,
        q_action: float | None = None,
        q_hypothesis: float | None = None,
        q_relevance: float | None = None,
        fault_class: str | None = None,
        status: str | None = None,
        metadata: JsonDict | None = None,
        review_id: str | None = None,
        event_id: str | None = None,
    ) -> ContextUnitPayload:
        if self.fail_q:
            raise ConnectionError("synapse q update failed")
        payload: ContextUnitPayload = {
            "synapse_id": synapse_id,
            "q_action": q_action,
            "q_hypothesis": q_hypothesis,
            "q_relevance": q_relevance,
            "status": status,
            "metadata": metadata or {},
            "event_id": event_id,
        }
        self.q_updates.append(payload)
        return payload

    async def retention_cleanup(
        self, *, tenant_id: str = "default", older_than_days: int = 30, episode_ids: list[str] | None = None
    ) -> int:
        if self.fail_cleanup:
            raise ConnectionError("retention cleanup failed")
        self.cleanup_episode_ids = list(episode_ids or [])
        return len(self.cleanup_episode_ids)

    async def prune_expired_blackboard(self, *, tenant_id: str) -> int:
        if self.fail_prune:
            raise ConnectionError("prune failed")
        self.prune_calls += 1
        return 2


def configure_memory_synthesis_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    tenants: str = "acme,beta",
    enabled: str = "true",
    trigger_mode: str = "admin",
) -> None:
    reset_config()
    reset_core_config()
    reset_tenant_round_robin()
    monkeypatch.setenv("WORKER_TENANTS", tenants)
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENABLED", enabled)
    monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", trigger_mode)
    monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "true")


def reset_memory_synthesis_env() -> None:
    reset_config()
    reset_core_config()
    reset_tenant_round_robin()


def episode(
    episode_id: str,
    *,
    user_id: str = "user-1",
    metadata: JsonDict | None = None,
    source_hash: str = "sha256:test",
) -> EpisodeDict:
    return {
        "id": episode_id,
        "tenant_id": "acme",
        "user_id": user_id,
        "content": "old episode",
        "created_at": "2026-01-01T00:00:00Z",
        "metadata": metadata or {},
        "source_hash": source_hash,
        "graph_run_id": f"run-{episode_id}",
    }


def grpc_episode(episode_id: str, *, metadata: JsonDict) -> EpisodeDict:
    return {
        "id": episode_id,
        "tenant_id": "acme",
        "user_id": "user-1",
        "content": "old episode",
        "created_at": "2026-01-01T00:00:00Z",
        "metadata": metadata,
    }
