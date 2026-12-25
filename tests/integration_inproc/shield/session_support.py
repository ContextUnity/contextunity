"""Shield-issued session bearers minted through the production signing client."""

from __future__ import annotations

import asyncio

from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.signing import HmacBackend
from contextunity.core.signing.shield_client import request_session_token


async def mint_node_session(shield_grpc_addr: str, node_token: ContextToken) -> str:
    """Exchange one attenuated node token for the Shield session bearer it represents."""
    bearer, _kid, _expires_at = await asyncio.to_thread(
        request_session_token,
        "test-project",
        shield_grpc_addr,
        HmacBackend("test-project", "test-secret-1234"),
        None,
        node_token,
    )
    return bearer


async def mint_session(shield_grpc_addr: str, *, permissions: tuple[str, ...]) -> str:
    """Mint a session bearer for the seeded test project with exactly ``permissions``."""
    requested = TokenBuilder().mint_root(user_ctx={}, permissions=permissions, ttl_s=3600.0)
    return await mint_node_session(shield_grpc_addr, requested)


__all__ = ["mint_node_session", "mint_session"]
