"""Tests for WorkerConfig."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from contextunity.core.config import reset_core_config
from contextunity.worker.config import (
    ConsolidationCycleConfig,
    EmbeddingEnrichmentConfig,
    WorkerConfig,
    get_config,
    reset_config,
)
from pydantic import ValidationError


@pytest.fixture(autouse=True)
def reset_worker_config() -> Iterator[None]:
    """Keep config and shared-config registries isolated between cases."""
    reset_config()
    reset_core_config()
    yield
    reset_config()
    reset_core_config()


class TestWorkerConfig:
    """Test WorkerConfig defaults, env loading, and fail-closed validators."""

    def test_brain_endpoint_default(self) -> None:
        config = WorkerConfig()
        assert config.brain_endpoint == "localhost:50051"
        assert config.brain_url == "localhost:50051"
        assert config.memory_synthesis_enabled is False
        assert config.memory_synthesis_trigger_mode == "admin"
        assert config.memory_synthesis_observability_enabled is False
        assert config.memory_synthesis_udb_enabled is False
        assert config.memory_synthesis_observer_max_attempts == 2
        assert config.memory_synthesis_max_trace_steps == 16
        assert config.consolidation_cycle.enabled is False
        assert config.consolidation_cycle.max_activity_attempts == 2

    def test_get_config_loads_shared_and_worker_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reset_config()
        reset_core_config()

        monkeypatch.setenv("TEMPORAL_HOST", "temporal.prod:7233")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("WORKER_PORT", "50099")
        monkeypatch.setenv("CU_BRAIN_GRPC_URL", "brain.remote:50051")
        monkeypatch.setenv("REDIS_URL", "redis://test:6379/1")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_ENABLED", "true")
        monkeypatch.setenv("WORKER_EMBEDDING_ENRICHMENT_ENABLED", "true")
        monkeypatch.setenv("WORKER_TENANTS", "tenant-a")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_TRIGGER_MODE", "scheduled")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_BATCH_SIZE", "25")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_OBSERVABILITY_ENABLED", "true")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_UDB_ENABLED", "true")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_OBSERVER_MAX_ATTEMPTS", "3")
        monkeypatch.setenv("WORKER_MEMORY_SYNTHESIS_MAX_TRACE_STEPS", "12")
        monkeypatch.setenv("WORKER_CONSOLIDATION_CYCLE_ENABLED", "true")
        monkeypatch.setenv("WORKER_CONSOLIDATION_CYCLE_MAX_ACTIVITY_ATTEMPTS", "3")

        config = get_config()

        assert config.temporal_host == "temporal.prod:7233"
        assert config.log_level == "DEBUG"
        assert config.port == 50099
        assert config.brain_url == "brain.remote:50051"
        assert config.brain_endpoint == "brain.remote:50051"
        assert config.memory_synthesis_enabled is True
        assert config.memory_synthesis_trigger_mode == "scheduled"
        assert config.memory_synthesis_batch_size == 25
        assert config.memory_synthesis_observability_enabled is True
        assert config.memory_synthesis_udb_enabled is True
        assert config.memory_synthesis_observer_max_attempts == 3
        assert config.memory_synthesis_max_trace_steps == 12
        assert config.consolidation_cycle.enabled is True
        assert config.consolidation_cycle.max_activity_attempts == 3

    def test_consolidation_requires_project_tenant(self) -> None:
        with pytest.raises(ValidationError, match="WORKER_TENANTS is required when Consolidation Cycle is enabled"):
            WorkerConfig(consolidation_cycle=ConsolidationCycleConfig(enabled=True))

    def test_udb_requires_synthesis_observability(self) -> None:
        with pytest.raises(ValidationError, match="UDB reporting requires observability"):
            WorkerConfig(memory_synthesis_udb_enabled=True)

    def test_embedding_enrichment_requires_worker_tenants(self) -> None:
        with pytest.raises(ValidationError, match="WORKER_TENANTS is required when embedding enrichment is enabled"):
            WorkerConfig(embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True))

    def test_embedding_enrichment_rejects_reserved_worker_tenant(self) -> None:
        with pytest.raises(ValidationError, match="reserved tenants are not allowed"):
            WorkerConfig(
                worker_tenants="_system",
                embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True),
            )

    def test_memory_synthesis_requires_embedding_enrichment(self) -> None:
        with pytest.raises(ValidationError, match="Memory Synthesis requires embedding_enrichment.enabled=true"):
            WorkerConfig(memory_synthesis_enabled=True, worker_tenants="tenant-a")

    def test_memory_synthesis_requires_project_tenant(self) -> None:
        with pytest.raises(ValidationError, match="Memory Synthesis requires at least one project tenant"):
            WorkerConfig(
                memory_synthesis_enabled=True,
                worker_tenants="_doc",
                embedding_enrichment=EmbeddingEnrichmentConfig(enabled=True),
            )

    def test_rejects_unknown_security_field(self) -> None:
        with pytest.raises(ValidationError, match="tls_require_client_authx"):
            WorkerConfig.model_validate({"tls_require_client_authx": False})


class TestGetConfig:
    """Test get_config() singleton lifecycle."""

    def test_get_config_is_singleton_until_reset(self) -> None:
        reset_config()
        reset_core_config()

        first = get_config()
        assert get_config() is first

        reset_config()
        assert get_config() is not first

    def test_reset_also_resets_config_derived_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from contextunity.worker.core import brain_token

        reset_config()
        reset_core_config()
        brain_token.reset_brain_signing_backend()

        backends = iter((object(), object()))

        def _next_backend(*_args: object, **_kwargs: object) -> object:
            return next(backends)

        monkeypatch.setattr("contextunity.core.signing.configure_service_signing_backend", _next_backend)

        first_cfg = get_config()
        first_backend = brain_token.ensure_brain_signing_backend()

        reset_config()

        second_cfg = get_config()
        second_backend = brain_token.ensure_brain_signing_backend()

        assert second_cfg is not first_cfg
        assert first_backend is not second_backend
