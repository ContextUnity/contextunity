"""
Tests for WorkerConfig.

NOTE: GardenerConfig, service_name, from_env() etc. were part of a design spec
that has not been implemented yet. Those tests are kept as a reminder but skipped.
"""

import pytest
from contextworker.config import WorkerConfig


class TestWorkerConfig:
    """Test WorkerConfig defaults and environment loading."""

    def test_default_values(self):
        """Test WorkerConfig has correct defaults."""
        config = WorkerConfig()

        assert config.log_level == "INFO"
        assert config.temporal_host == "localhost:7233"
        assert config.temporal_namespace == "default"

    def test_brain_endpoint_default(self):
        """Test brain endpoint default."""
        config = WorkerConfig()

        assert config.brain_endpoint == "localhost:50051"

    def test_custom_env_values(self, monkeypatch):
        """Test WorkerConfig loads from environment."""
        monkeypatch.setenv("TEMPORAL_HOST", "temporal.prod:7233")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")

        # Reset singleton
        import contextworker.config as cfg

        cfg._config = None

        config = WorkerConfig()

        assert config.temporal_host == "temporal.prod:7233"
        assert config.log_level == "DEBUG"

        # Restore singleton
        cfg._config = None


@pytest.mark.skip(reason="GardenerConfig not yet implemented — design spec only")
class TestGardenerConfig:
    """Test GardenerConfig defaults and validation (design spec)."""

    def test_default_values(self):
        pass

    def test_custom_values(self):
        pass
