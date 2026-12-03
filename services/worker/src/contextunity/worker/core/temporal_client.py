"""Shared Temporal client construction for Worker runtimes."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from temporalio.client import Client
from temporalio.contrib.pydantic import pydantic_data_converter
from temporalio.service import TLSConfig

if TYPE_CHECKING:
    from contextunity.worker.config import WorkerConfig

logger = get_contextunit_logger(__name__)


def _read_pem(path: str | None, setting: str) -> bytes | None:
    if not path:
        return None
    try:
        return Path(path).read_bytes()
    except OSError as exc:
        raise ConfigurationError(f"{setting} is not readable: {path}") from exc


def _temporal_tls_config(config: WorkerConfig) -> TLSConfig | None:
    """Build the Temporal TLS/mTLS settings from Worker config.

    Returns:
        ``TLSConfig`` when ``temporal_tls_enabled`` is set, otherwise None. A
        non-local Worker without TLS logs a warning: the Temporal frontend then
        accepts workflow starts from any host that can reach it.

    Raises:
        ConfigurationError: A configured certificate or key file is unreadable.
    """
    if not config.temporal_tls_enabled:
        if not config.local_mode:
            logger.warning(
                "Temporal client connects WITHOUT TLS to %s; any host reaching the Temporal frontend can "
                "start or signal workflows. Set TEMPORAL_TLS_ENABLED and client certificates for production.",
                config.temporal_host,
            )
        return None
    return TLSConfig(
        server_root_ca_cert=_read_pem(config.temporal_tls_ca_cert, "TEMPORAL_TLS_CA_CERT"),
        domain=config.temporal_tls_server_name,
        client_cert=_read_pem(config.temporal_tls_client_cert, "TEMPORAL_TLS_CLIENT_CERT"),
        client_private_key=_read_pem(config.temporal_tls_client_key, "TEMPORAL_TLS_CLIENT_KEY"),
    )


async def connect_temporal_client(host: str) -> Client:
    """Connect using Worker config, its TLS settings, and the typed workflow/activity converter."""
    from contextunity.worker.config import get_config

    config = get_config()
    return await Client.connect(
        host,
        namespace=config.temporal_namespace,
        data_converter=pydantic_data_converter,
        tls=_temporal_tls_config(config) or False,
    )


__all__ = ["connect_temporal_client"]
