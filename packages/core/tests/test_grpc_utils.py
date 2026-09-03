"""Public gRPC channel configuration validation seams."""

from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core import SharedConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.grpc_utils import create_channel, create_channel_sync


def test_sync_channel_requires_client_credentials_when_mtls_required(tmp_path: Path) -> None:
    ca_path = tmp_path / "ca.crt"
    ca_path.write_bytes(b"ca")
    config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert=str(ca_path),
        tls_require_client_auth=True,
    )
    with pytest.raises(ConfigurationError, match="GRPC_TLS_CLIENT_CERT"):
        create_channel_sync("shield.internal:50054", config=config)


def test_async_channel_rejects_partial_client_credentials(tmp_path: Path) -> None:
    ca_path = tmp_path / "ca.crt"
    ca_path.write_bytes(b"ca")
    config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert=str(ca_path),
        tls_client_cert="/service/client.crt",
        tls_require_client_auth=False,
    )
    with pytest.raises(ConfigurationError, match="GRPC_TLS_CLIENT_KEY"):
        create_channel("shield.internal:50054", config=config)


pytestmark = pytest.mark.unit
