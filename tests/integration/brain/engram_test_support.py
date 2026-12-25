"""Public local fixtures for real Engram transport and process tests."""

from __future__ import annotations

import subprocess
import sys
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager

import grpc
from contextunity.brain.core.config import BrainConfig, EmbeddingProviderConfig, PostgresConfig
from contextunity.brain.core.config.main import EngramsConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token
from contextunity.core.tokens import ProjectBound, TokenBuilder

from services.brain.tests.engram_evidence_test_support import TENANT_ID, USER_ID

PLATFORM_SECRET = "engram-curation-inproc-secret"


class DeterministicEmbedder:
    """Keep real BrainService tests independent from embedding infrastructure."""

    def embed(self, text: str) -> list[float]:
        del text
        return [0.0] * 8

    async def embed_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_query_async(self, text: str) -> list[float]:
        return self.embed(text)

    async def embed_document_async(self, text: str) -> list[float]:
        return self.embed(text)


def engram_config(*, enabled: bool = True) -> BrainConfig:
    """Return isolated SQLite-compatible Brain configuration for a real server."""
    return BrainConfig(
        debug=True,
        local_mode=True,
        redis=RedisConfig(enabled=False),
        shield_url="",
        security=SharedSecurityConfig(platform_secret=PLATFORM_SECRET),
        postgres=PostgresConfig(vector_dim=8),
        embeddings=EmbeddingProviderConfig(provider="deterministic", dimension=8, space_id="engrams-inproc-v1"),
        engrams=EngramsConfig(enabled=enabled),
    )


def store_local_cli_profile(env: Mapping[str, str]) -> None:
    """Store the ``local`` operator profile that CLI ``--profile`` resolves, through ``local auth login``."""
    subprocess.run(
        [sys.executable, "-m", "contextunity.cli.main", "local", "auth", "login"],
        cwd=env["CU_CONFIG_DIR"],
        env=dict(env),
        check=True,
        capture_output=True,
        timeout=20,
    )


@asynccontextmanager
async def brain_server(service: BrainService, config: BrainConfig) -> AsyncGenerator[str, None]:
    """Serve the production Brain service through its authorization interceptor."""
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(0)


def build_test_token(*permissions: str, user_id: str = USER_ID) -> ContextToken:
    """Mint a bounded user-, project-, and tenant-bound local test bearer."""
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=(TENANT_ID,),
        user_id=user_id,
        agent_id="engram-curation-inproc",
    )


def engram_verified_subject(*, user_id: str = USER_ID) -> EngramVerifiedSubject:
    """Derive a curation subject from the same verified local test authority."""
    token = build_test_token(Permissions.BRAIN_WRITE, user_id=user_id)
    auth_context = VerifiedAuthContext.from_token(
        token,
        "engram-inproc-subject",
        project_binding=ProjectBound("platform"),
        active_tenant=TENANT_ID,
    )
    return EngramVerifiedSubject.from_auth_context(auth_context, tenant_id=TENANT_ID)


def serialized_test_token(*permissions: str) -> str:
    """Return the CLI bearer form of the same bounded test token."""
    return serialize_token(build_test_token(*permissions), backend=HmacBackend("platform", PLATFORM_SECRET))


def brain_client(host: str, *permissions: str, user_id: str = USER_ID) -> BrainClient:
    """Build the generated public SDK client with the bounded test bearer."""
    return BrainClient(
        host=host,
        token=build_test_token(*permissions, user_id=user_id),
        tenant_id=TENANT_ID,
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


def brain_service(store: BrainStorageProtocol) -> BrainService:
    """Compose production BrainService with deterministic local embeddings."""
    return BrainService(storage=store, embedder=DeterministicEmbedder())


__all__ = (
    "PLATFORM_SECRET",
    "build_test_token",
    "brain_client",
    "brain_server",
    "brain_service",
    "engram_config",
    "serialized_test_token",
    "store_local_cli_profile",
)
