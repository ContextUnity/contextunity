"""Temporal namespace and TLS propagation at the Worker SDK boundary."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from unittest.mock import patch

import pytest
from contextunity.core.config import reset_core_config
from contextunity.core.exceptions import ConfigurationError
from contextunity.worker.config import reset_config
from contextunity.worker.core import temporal_client
from contextunity.worker.core.worker import get_temporal_client
from pydantic import ValidationError
from temporalio.service import TLSConfig


def _connect_with_env(env: dict[str, str]) -> tuple[str, dict[str, object]]:
    calls: list[tuple[str, dict[str, object]]] = []

    async def record_connect(host: str, **kwargs: object) -> object:
        calls.append((host, kwargs))
        return object()

    reset_config()
    reset_core_config()
    try:
        with (
            patch.dict(os.environ, {"TEMPORAL_HOST": "temporal.test:7233", **env}, clear=True),
            patch.object(temporal_client.Client, "connect", record_connect),
        ):
            asyncio.run(get_temporal_client())
    finally:
        reset_config()
        reset_core_config()
    assert len(calls) == 1
    return calls[0]


@pytest.mark.parametrize(
    ("env", "namespace"),
    [({}, "default"), ({"TEMPORAL_NAMESPACE": "payments"}, "payments")],
)
def test_temporal_client_connect_uses_configured_namespace_without_tls(
    env: dict[str, str], namespace: str, caplog: pytest.LogCaptureFixture
) -> None:
    """Plaintext stays an explicit, loudly logged posture outside local mode."""
    host, kwargs = _connect_with_env(env)

    assert host == "temporal.test:7233"
    assert kwargs["namespace"] == namespace
    assert kwargs["tls"] is False
    assert "WITHOUT TLS" in caplog.text


def test_temporal_client_connect_passes_mtls_material(tmp_path: Path) -> None:
    """Configured CA and client certificate material reaches the Temporal connect boundary."""
    files = {name: tmp_path / f"{name}.pem" for name in ("ca", "cert", "key")}
    for name, path in files.items():
        _ = path.write_bytes(f"{name}-pem".encode())

    _, kwargs = _connect_with_env(
        {
            "TEMPORAL_TLS_ENABLED": "true",
            "TEMPORAL_TLS_CA_CERT": str(files["ca"]),
            "TEMPORAL_TLS_CLIENT_CERT": str(files["cert"]),
            "TEMPORAL_TLS_CLIENT_KEY": str(files["key"]),
            "TEMPORAL_TLS_SERVER_NAME": "temporal.internal",
        }
    )

    assert kwargs["tls"] == TLSConfig(
        server_root_ca_cert=b"ca-pem",
        domain="temporal.internal",
        client_cert=b"cert-pem",
        client_private_key=b"key-pem",
    )


@pytest.mark.parametrize(
    ("env", "error"),
    [
        ({"TEMPORAL_TLS_ENABLED": "true", "TEMPORAL_TLS_CLIENT_CERT": "/tmp/c.pem"}, ValidationError),
        ({"TEMPORAL_TLS_CA_CERT": "/tmp/ca.pem"}, ValidationError),
        ({"TEMPORAL_TLS_ENABLED": "true", "TEMPORAL_TLS_CA_CERT": "/nonexistent/ca.pem"}, ConfigurationError),
    ],
    ids=["client-cert-without-key", "tls-material-while-disabled", "unreadable-ca"],
)
def test_temporal_client_rejects_incomplete_tls_config_before_connecting(
    env: dict[str, str], error: type[Exception]
) -> None:
    with pytest.raises(error):
        _ = _connect_with_env(env)
