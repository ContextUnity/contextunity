"""Tests for ZeroConfig."""

from contextunity.zero.config import ZeroConfig, get_config


class TestZeroConfig:
    """Test ZeroConfig defaults and env loading."""

    def test_default_values(self):
        """Verify defaults are privacy-safe."""
        config = ZeroConfig()

        assert config.zero_enabled is False
        assert config.anonymize_outbound is True
        assert config.restore_inbound is True
        assert config.persona_enabled is False
        assert config.default_persona == "neutral"
        assert config.session_key_ttl_seconds == 3600
        assert config.audit_enabled is True

    def test_env_prefix(self, monkeypatch):
        """Verify CU_ZERO_ env prefix works."""
        monkeypatch.setenv("CU_ZERO_ENABLED", "true")
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("CU_ZERO_DEFAULT_PERSONA", "professional")

        from contextunity.zero.config import reset_config

        reset_config()
        config = get_config()

        assert config.zero_enabled is True
        assert config.log_level == "DEBUG"
        assert config.default_persona == "professional"

    def test_get_config_singleton(self):
        """Verify get_config returns singleton."""
        from contextunity.zero.config import reset_config

        reset_config()
        c1 = get_config()
        c2 = get_config()
        assert c1 is c2
        reset_config()  # cleanup
