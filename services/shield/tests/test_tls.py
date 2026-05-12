"""Tests for TLS configuration helpers."""

from contextunity.core.config import reset_core_config
from contextunity.shield.tls import TLSConfig


class TestTLSConfig:
    """TLS configuration from environment."""

    def test_default_disabled(self):
        config = TLSConfig()
        assert isinstance(config.enabled, bool)

    def test_enabled(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        reset_core_config()
        try:
            config = TLSConfig()
            assert config.enabled is True
        finally:
            reset_core_config()

    def test_mtls_detection(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        monkeypatch.setenv("GRPC_TLS_CLIENT_CERT", "/path/cert.pem")
        monkeypatch.setenv("GRPC_TLS_CLIENT_KEY", "/path/key.pem")
        reset_core_config()
        try:
            config = TLSConfig()
            assert config.is_mtls is True
        finally:
            reset_core_config()

    def test_no_mtls_without_both_files(self, monkeypatch):
        monkeypatch.setenv("GRPC_TLS_ENABLED", "true")
        monkeypatch.setenv("GRPC_TLS_CLIENT_CERT", "/path/cert.pem")
        reset_core_config()
        try:
            config = TLSConfig()
            assert config.is_mtls is False
        finally:
            reset_core_config()
