"""Tests for WorkerConfig."""

from __future__ import annotations

import pytest
from contextunity.core.config import reset_core_config
from contextunity.worker.config import WorkerConfig, get_config, reset_config
from pydantic import ValidationError


class TestWorkerConfig:
    """Test WorkerConfig defaults and environment loading."""

    def test_brain_endpoint_default(self):
        """brain_endpoint property delegates to inherited brain_url."""
        config = WorkerConfig()
        assert config.brain_endpoint == "localhost:50051"
        assert config.brain_url == "localhost:50051"
        assert config.memory_synthesis_enabled is False
        assert config.memory_synthesis_trigger_mode == "admin"
        assert config.memory_synthesis_observability_enabled is False
        assert config.memory_synthesis_udb_enabled is False
        assert config.memory_synthesis_observer_max_attempts == 2
        assert config.memory_synthesis_max_trace_steps == 16

    def test_custom_env_values(self, monkeypatch):
        """SharedConfig fields (temporal_host) loaded via load_service_config."""
        reset_config()
        reset_core_config()

        monkeypatch.setenv("TEMPORAL_HOST", "temporal.prod:7233")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("WORKER_PORT", "50099")

        config = get_config()

        assert config.temporal_host == "temporal.prod:7233"
        assert config.log_level == "DEBUG"
        assert config.port == 50099

    def test_worker_config_from_env(self, monkeypatch):
        """CU_BRAIN_GRPC_URL maps to brain_url (and brain_endpoint alias)."""
        reset_config()
        reset_core_config()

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

        config = get_config()
        assert config.brain_url == "brain.remote:50051"
        assert config.brain_endpoint == "brain.remote:50051"
        assert config.memory_synthesis_enabled is True
        assert config.memory_synthesis_trigger_mode == "scheduled"
        assert config.memory_synthesis_batch_size == 25
        assert config.memory_synthesis_observability_enabled is True
        assert config.memory_synthesis_udb_enabled is True
        assert config.memory_synthesis_observer_max_attempts == 3
        assert config.memory_synthesis_max_trace_steps == 12

    def test_udb_requires_synthesis_observability(self):
        with pytest.raises(ValidationError, match="UDB reporting requires observability"):
            WorkerConfig(memory_synthesis_udb_enabled=True)

    def test_rejects_unknown_security_field(self):
        with pytest.raises(ValidationError, match="tls_require_client_authx"):
            WorkerConfig.model_validate({"tls_require_client_authx": False})


class TestGetConfig:
    """Test get_config() singleton."""

    def test_returns_singleton(self):
        reset_config()
        reset_core_config()

        c1 = get_config()
        c2 = get_config()
        assert c1 is c2

    def test_reset_creates_new(self):
        reset_config()
        reset_core_config()

        c1 = get_config()
        reset_config()
        c2 = get_config()
        assert c1 is not c2

    def test_reset_also_resets_config_derived_auth(self, monkeypatch: pytest.MonkeyPatch) -> None:
        reset_calls: list[None] = []
        monkeypatch.setattr(
            "contextunity.worker.core.brain_token.reset_brain_signing_backend",
            lambda: reset_calls.append(None),
        )

        reset_config()

        assert reset_calls == [None]
