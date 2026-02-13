"""gRPC TLS configuration — secure channel creation helpers.

gRPC natively supports TLS, but by default channels are insecure.
This module provides helpers to create TLS-secured channels with
proper certificate handling.

In dev mode: insecure channels are fine (localhost only).
In production: TLS is mandatory for inter-service communication.

Usage:
    from contextshield.tls import create_secure_channel, TLSConfig

    config = TLSConfig()  # reads from env
    channel = create_secure_channel("brain:50051", config)
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass
class TLSConfig:
    """TLS configuration for gRPC channels.

    Reads from environment variables:
        GRPC_TLS_ENABLED: Master toggle (default: false in dev)
        GRPC_TLS_CA_CERT: CA certificate path (for verifying servers)
        GRPC_TLS_CLIENT_CERT: Client certificate path (for mTLS)
        GRPC_TLS_CLIENT_KEY: Client private key path (for mTLS)
    """

    enabled: bool = False
    ca_cert_path: str = ""
    client_cert_path: str = ""
    client_key_path: str = ""

    def __post_init__(self) -> None:
        self.enabled = os.environ.get(
            "GRPC_TLS_ENABLED", str(self.enabled)
        ).lower() in ("true", "1", "yes")
        self.ca_cert_path = os.environ.get("GRPC_TLS_CA_CERT", self.ca_cert_path)
        self.client_cert_path = os.environ.get(
            "GRPC_TLS_CLIENT_CERT", self.client_cert_path
        )
        self.client_key_path = os.environ.get(
            "GRPC_TLS_CLIENT_KEY", self.client_key_path
        )

    @property
    def is_mtls(self) -> bool:
        """Whether mutual TLS (mTLS) is configured."""
        return bool(self.client_cert_path and self.client_key_path)


def _read_file(path: str) -> bytes:
    """Read a file, raising clear error if not found."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"TLS file not found: {path}")
    return p.read_bytes()


def create_secure_channel(
    target: str,
    config: TLSConfig | None = None,
):
    """Create a gRPC channel (secure or insecure based on config).

    Args:
        target: gRPC target address (e.g. "brain:50051").
        config: TLS configuration. If None, reads from env.

    Returns:
        grpc.Channel (secure or insecure).
    """
    import grpc

    config = config or TLSConfig()

    if not config.enabled:
        logger.debug("TLS disabled — using insecure channel to %s", target)
        return grpc.insecure_channel(target)

    # Load CA certificate
    ca_cert = _read_file(config.ca_cert_path) if config.ca_cert_path else None

    if config.is_mtls:
        # Mutual TLS — both sides authenticate
        client_cert = _read_file(config.client_cert_path)
        client_key = _read_file(config.client_key_path)

        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
            private_key=client_key,
            certificate_chain=client_cert,
        )
        logger.info("mTLS channel to %s (CA=%s)", target, config.ca_cert_path)
    else:
        # Server-side TLS only
        credentials = grpc.ssl_channel_credentials(
            root_certificates=ca_cert,
        )
        logger.info("TLS channel to %s (CA=%s)", target, config.ca_cert_path)

    return grpc.secure_channel(target, credentials)


def create_server_credentials(
    *,
    cert_path: str = "",
    key_path: str = "",
    ca_cert_path: str = "",
    require_client_cert: bool = False,
):
    """Create gRPC server credentials for TLS.

    Args:
        cert_path: Server certificate path (or GRPC_TLS_SERVER_CERT env).
        key_path: Server private key path (or GRPC_TLS_SERVER_KEY env).
        ca_cert_path: CA cert for client verification (mTLS).
        require_client_cert: Require client certificates (mTLS).

    Returns:
        grpc.ServerCredentials.
    """
    import grpc

    cert_path = cert_path or os.environ.get("GRPC_TLS_SERVER_CERT", "")
    key_path = key_path or os.environ.get("GRPC_TLS_SERVER_KEY", "")

    if not cert_path or not key_path:
        raise ValueError(
            "Server TLS requires GRPC_TLS_SERVER_CERT and GRPC_TLS_SERVER_KEY"
        )

    server_cert = _read_file(cert_path)
    server_key = _read_file(key_path)

    ca_cert = _read_file(ca_cert_path) if ca_cert_path else None

    return grpc.ssl_server_credentials(
        private_key_certificate_chain_pairs=[(server_key, server_cert)],
        root_certificates=ca_cert,
        require_client_auth=require_client_cert,
    )


__all__ = [
    "TLSConfig",
    "create_secure_channel",
    "create_server_credentials",
]
