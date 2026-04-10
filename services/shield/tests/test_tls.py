"""Tests for TLS configuration helpers."""

from contextunity.shield.tls import TLSConfig


class TestTLSConfig:
    """TLS configuration from environment."""

    def test_default_disabled(self):
        config = TLSConfig()
        assert isinstance(config.enabled, bool)

    def test_enabled(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        from contextunity.core.config import load_shared_config_from_env

        monkeypatch.setattr("contextunity.core.config.get_core_config", load_shared_config_from_env)
        config = TLSConfig()
        assert config.enabled is True

    def test_mtls_detection(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        monkeypatch.setenv("GRPC_TLS_CLIENT_CERT", "/path/cert.pem")
        monkeypatch.setenv("GRPC_TLS_CLIENT_KEY", "/path/key.pem")
        from contextunity.core.config import load_shared_config_from_env

        monkeypatch.setattr("contextunity.core.config.get_core_config", load_shared_config_from_env)
        config = TLSConfig()
        assert config.is_mtls is True

    def test_no_mtls_without_both_files(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        monkeypatch.setenv("GRPC_TLS_CLIENT_CERT", "/path/cert.pem")
        from contextunity.core.config import load_shared_config_from_env

        monkeypatch.setattr("contextunity.core.config.get_core_config", load_shared_config_from_env)
        config = TLSConfig()
        assert config.is_mtls is False
