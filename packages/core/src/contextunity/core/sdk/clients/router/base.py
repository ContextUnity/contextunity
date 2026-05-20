"""Shared utilities for async/sync Router clients.
Provides ``get_metadata()`` for building gRPC call metadata with
tenant context and token, used by both ``RouterClient`` and ``SyncRouterClient``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.logging import get_contextunit_logger
from contextunity.core.sdk.identity import get_tenant_id

from ...contextunit import ContextUnit

if TYPE_CHECKING:
    from contextunity.core import ContextToken

logger = get_contextunit_logger(__name__)


def get_metadata(
    token: ContextToken | None,
    custom_metadata: dict[str, object] | None = None,
) -> list[tuple[str, str]]:
    """Get gRPC metadata with token for requests.

    Args:
        token (ContextToken | None): The security token for authentication.
        custom_metadata (dict[str, object] | None): The custom metadata parameter.

    Returns:
        list[tuple[str, str]]: A list of list[tuple[str, str]].
    """
    from contextunity.core import create_grpc_metadata_with_token
    from contextunity.core.sdk.identity import mint_client_token
    from contextunity.core.signing import get_signing_backend

    if token is None:
        user_id = custom_metadata.get("user_id") if custom_metadata else None
        actual_token: ContextToken | str = mint_client_token(
            user_id=str(user_id) if user_id else None,
        )
    else:
        actual_token = token

    if isinstance(actual_token, str):
        return [("authorization", f"Bearer {actual_token}")]

    backend = get_signing_backend()
    return create_grpc_metadata_with_token(actual_token, backend=backend)


def build_default_metadata() -> dict[str, str]:
    """Build default metadata dict with tenant_id and platform.

    Returns:
        dict[str, str]: A dictionary containing the results.
    """
    from contextunity.core.config import get_core_config

    config = get_core_config()

    meta: dict[str, str] = {"tenant_id": get_tenant_id()}
    if config.cu_platform:
        meta["platform"] = config.cu_platform

    return meta


__all__ = [
    "ContextUnit",
    "build_default_metadata",
    "get_metadata",
    "logger",
]
