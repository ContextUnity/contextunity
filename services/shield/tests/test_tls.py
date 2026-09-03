"""Tests for TLS configuration helpers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

import pytest
from contextunity.core.config import reset_core_config
from contextunity.shield.tls import TLSConfig

_TLS_ENVIRONMENT = (
    "GRPC_TLS_ENABLED",
    "GRPC_TLS_CA_CERT",
    "GRPC_TLS_CLIENT_CERT",
    "GRPC_TLS_CLIENT_KEY",
)


@contextmanager
def tls_configuration(**environment: str) -> Generator[None, None, None]:
    """Isolate TLS environment settings and their cached Core configuration."""
    try:
        with pytest.MonkeyPatch.context() as monkeypatch:
            for name in _TLS_ENVIRONMENT:
                monkeypatch.delenv(name, raising=False)
            for name, value in environment.items():
                monkeypatch.setenv(name, value)
            reset_core_config()
            yield
    finally:
        reset_core_config()


class TestTLSConfig:
    """TLS configuration from environment."""

    def test_default_disabled(self) -> None:
        with tls_configuration():
            assert TLSConfig().enabled is False

    def test_enabled(self) -> None:
        with tls_configuration(GRPC_TLS_ENABLED="true"):
            assert TLSConfig().enabled is True
        with tls_configuration():
            assert TLSConfig().enabled is False

    def test_mtls_detection(self) -> None:
        with tls_configuration(
            GRPC_TLS_ENABLED="true",
            GRPC_TLS_CLIENT_CERT="/path/cert.pem",
            GRPC_TLS_CLIENT_KEY="/path/key.pem",
        ):
            assert TLSConfig().is_mtls is True

    def test_no_mtls_without_both_files(self) -> None:
        with tls_configuration(
            GRPC_TLS_ENABLED="true",
            GRPC_TLS_CLIENT_CERT="/path/cert.pem",
        ):
            assert TLSConfig().is_mtls is False
        with tls_configuration(
            GRPC_TLS_ENABLED="true",
            GRPC_TLS_CLIENT_KEY="/path/key.pem",
        ):
            assert TLSConfig().is_mtls is False
