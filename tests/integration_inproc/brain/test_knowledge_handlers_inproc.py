"""Real grpc.aio ingest, upsert, and delete contracts for canonical knowledge handlers."""

from __future__ import annotations

from base64 import b64encode
from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import override

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig
from contextunity.brain.service.handlers import cell_write
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.ed25519 import Ed25519Backend
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.search_cells import CellKind, CellVisibility
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import TokenKind
from contextunity.core.types import JsonDict
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from services.brain.tests.integration.knowledge_handlers_lifecycle_support import (
    SourceRevision,
    read_source_lifecycle,
)
from tests.integration_inproc.brain.harness import BrainHarness
from tests.integration_inproc.brain.knowledge_handlers_support import (
    knowledge_client,
    knowledge_harness,
    knowledge_metadata,
    knowledge_token,
    source_command,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]


class _ShieldSessionSigner(HmacBackend):
    """Sign client metadata with the platform project's Shield session key."""

    def __init__(self, signer: Ed25519Backend) -> None:
        super().__init__("platform", project_secret="unused")
        self._signer = signer

    @override
    def create_grpc_metadata(self, token: ContextToken | str) -> GrpcMetadata:
        assert isinstance(token, ContextToken)
        return (("authorization", f"Bearer {serialize_token(token, backend=self._signer)}"),)


class _ShieldSessionHarness(BrainHarness):
    """Sign and verify with a Shield project key, so session tokens reach the handlers."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        super().__init__()
        kid = "platform:session-v1"
        private_key = Ed25519PrivateKey.generate()
        private_path = tmp_path / "session.key"
        _ = private_path.write_bytes(
            private_key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
        )
        public_key_b64 = b64encode(
            private_key.public_key().public_bytes(
                serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
            )
        ).decode()

        async def fetch_public_key(*_args: object, **_kwargs: object) -> tuple[str, str]:
            return public_key_b64, kid

        monkeypatch.setattr("contextunity.core.token_utils.fetch_project_public_key_async", fetch_public_key)
        # Verified fixture keys land in a test-local cache; teardown restores Core's process-global one.
        monkeypatch.setattr(
            "contextunity.core.security.backend_resolver._session_verifiers", OrderedDict[tuple[str, str], object]()
        )
        self._session_signer = _ShieldSessionSigner(Ed25519Backend(private_key_path=str(private_path), kid=kid))

    @override
    def _build_interceptors(self, resolved_config: BrainConfig) -> list[grpc.aio.ServerInterceptor]:
        return [BrainPermissionInterceptor(shield_url="fake-shield", config=resolved_config)]

    @override
    def _signing_backend(self, token: ContextToken) -> HmacBackend:
        return self._session_signer


class _CorruptProjectionStore(SqliteBrainStore):
    """Persist the cell, then return a projection with an unknown kind."""

    @override
    async def upsert_cell(
        self,
        *,
        tenant_id: str,
        cell_kind: CellKind,
        content: str,
        metadata: JsonDict | None = None,
        cell_id: str | None = None,
        user_id: str | None = None,
        scope_path: str | None = None,
        content_hash: str | None = None,
        source_type: str | None = None,
        source_ref: str | None = None,
        confidence: float = 0.5,
        visibility: CellVisibility = "tenant",
    ) -> JsonDict:
        result = await super().upsert_cell(
            tenant_id=tenant_id,
            cell_kind=cell_kind,
            content=content,
            metadata=metadata,
            cell_id=cell_id,
            user_id=user_id,
            scope_path=scope_path,
            content_hash=content_hash,
            source_type=source_type,
            source_ref=source_ref,
            confidence=confidence,
            visibility=visibility,
        )
        result["cell_kind"] = "corrupt"
        return result


async def test_upsert_rejects_corrupt_persisted_projection(tmp_path: Path) -> None:
    store = _CorruptProjectionStore(db_path=str(tmp_path / "upsert.sqlite3"), vector_dim=8)
    request = ContextUnit(
        payload={
            "tenant_id": "tenant-a",
            "cell_kind": "fact",
            "content": "A bounded fact",
            "visibility": "tenant",
        }
    )
    async with knowledge_harness(storage=store) as harness, harness.stub() as stub:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.UpsertCell(
                request.to_protobuf(contextunit_pb2),
                metadata=knowledge_metadata(harness, Permissions.BRAIN_WRITE),
            )

    assert error.value.code() is grpc.StatusCode.INTERNAL
    assert len(await store.query_cells(tenant_id="tenant-a")) == 1


async def test_ingest_parser_and_auth_reject_before_mutation() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness) as empty_permission_client:
            with pytest.raises(PlatformServiceError) as query_denied:
                await empty_permission_client.query_cells(tenant_id="tenant-a")
            assert query_denied.value.details["upstream_rpc"] == "QueryCells"
            assert "PERMISSION_DENIED" in query_denied.value.message
        async with knowledge_client(harness, Permissions.BRAIN_READ) as read_only_client:
            with pytest.raises(PlatformServiceError) as ingest_denied:
                await read_only_client.ingest_document(command=source_command())
            assert ingest_denied.value.details["upstream_rpc"] == "IngestDocument"
            assert "PERMISSION_DENIED" in ingest_denied.value.message
        async with harness.stub() as stub:
            with pytest.raises(grpc.aio.AioRpcError) as malformed:
                await stub.IngestDocument(
                    ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                    metadata=knowledge_metadata(harness, Permissions.BRAIN_WRITE),
                )

        assert malformed.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []


async def test_ingest_canonicalizes_tenant_and_preserves_source_provenance() -> None:
    async with knowledge_harness() as harness:
        store = harness.storage
        async with knowledge_client(harness, Permissions.BRAIN_WRITE) as client:
            result = await client.ingest_document(command=source_command())
            with pytest.raises(PlatformServiceError) as spoof_denied:
                await client.ingest_document(command=source_command(tenant_id="tenant-b"))
            assert spoof_denied.value.details["upstream_rpc"] == "IngestDocument"
            assert "PERMISSION_DENIED" in spoof_denied.value.message

        [cell] = await store.query_cells(tenant_id="tenant-a", scope_path="tenant_a.documents")
        snapshot = await store.read_immutable_source_revision(
            tenant_id="tenant-a", source_id=result.source_id, source_revision_id=result.revision_id
        )
        lifecycle = read_source_lifecycle(store, source_id=str(result.source_id), revision_id=str(result.revision_id))
        assert await store.query_cells(tenant_id="tenant-b") == []

    assert result.record_count == 1
    assert result.previous_revision_id is None
    assert lifecycle.revision == SourceRevision("ingest", "created", "active", 1, None)
    assert snapshot.tenant_id == "tenant-a"
    assert snapshot.source_id == result.source_id
    assert snapshot.source_revision_id == result.revision_id
    assert snapshot.members[0].record_key == "root"
    assert snapshot.members[0].scope_path == "tenant_a.documents"
    assert cell["source_type"] == "manual"
    assert cell["source_ref"] == "document-1"
    assert cell["scope_path"] == "tenant_a.documents"


async def test_upsert_canonical_hash_is_idempotent_and_readable() -> None:
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="manual"),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="stable fact",
    )
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE) as client:
            first = await client.upsert_cell(cell_kind="fact", content="stable fact")
            second = await client.upsert_cell(cell_kind="fact", content="stable fact")
        first_id = first["id"]
        assert isinstance(first_id, str)
        stored = await harness.storage.get_cell(tenant_id="tenant-a", cell_id=first_id)
        assert len(await harness.storage.query_cells(tenant_id="tenant-a")) == 1

    assert first_id == second["id"]
    assert first["content_hash"] == second["content_hash"] == expected_hash
    assert stored is not None
    assert stored["content_hash"] == expected_hash


@pytest.mark.parametrize(
    ("content", "content_hash", "source_type", "denial"),
    (
        ("uncommitted", "not-canonical", None, "content_hash assertion"),
        ("forged provenance", None, "synthesis", None),
    ),
    ids=("hash-assertion", "forged-source-type"),
)
async def test_upsert_rejects_client_asserted_identity_before_mutation(
    content: str, content_hash: str | None, source_type: str | None, denial: str | None
) -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError, match=denial):
                await client.upsert_cell(
                    cell_kind="fact", content=content, content_hash=content_hash, source_type=source_type
                )
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []


async def test_worker_upsert_owns_synthesis_identity_and_provenance() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(
            harness, Permissions.BRAIN_WRITE, service_token_id="worker-brain-service"
        ) as client:
            result = await client.upsert_cell(
                cell_kind="fact",
                content="worker synthesis",
                metadata={"fact_key": "worker-fact"},
                source_type="synthesis",
            )
        [stored] = await harness.storage.query_cells(tenant_id="tenant-a")
    expected_hash = canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type="synthesis", fact_key="worker-fact"),
        tenant_id="tenant-a",
        user_id=None,
        cell_kind="fact",
        content="worker synthesis",
    )
    assert result["source_type"] == "synthesis"
    assert stored["source_type"] == "synthesis"
    metadata = stored["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["fact_key"] == "worker-fact"
    assert result["id"] == stored["id"]
    assert result["content_hash"] == stored["content_hash"] == expected_hash


@pytest.mark.parametrize(
    ("kind", "token_id", "provenance", "compat", "source_type"),
    (
        (TokenKind.SERVICE, None, ("service:router-brain-service",), True, "auto_extract"),
        (None, "worker-brain-service", (), True, "synthesis"),
        (None, "worker-brain-service", (), False, None),
        (TokenKind.ROOT, None, ("service:worker-brain-service",), True, None),
        (TokenKind.ROOT, None, ("service:worker-brain-service",), False, None),
        (TokenKind.SESSION, None, ("service:worker-brain-service",), True, None),
        (TokenKind.SERVICE, None, (), True, None),
        (TokenKind.SERVICE, None, ("worker-brain-service",), True, None),
    ),
    ids=(
        "service-router",
        "legacy-worker",
        "legacy-compat-off",
        "forged-root",
        "forged-root-compat-off",
        "forged-session",
        "service-without-provenance",
        "service-unprefixed-provenance",
    ),
)
async def test_upsert_producer_follows_signed_service_claims(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    kind: TokenKind | None,
    token_id: str | None,
    provenance: tuple[str, ...],
    compat: bool,
    source_type: str | None,
) -> None:
    monkeypatch.setattr(cell_write, "LEGACY_TOKEN_ID_COMPAT_ENABLED", compat)
    session = kind is TokenKind.SESSION
    async with _ShieldSessionHarness(tmp_path, monkeypatch) if session else knowledge_harness() as harness:
        base = knowledge_token(harness, Permissions.BRAIN_WRITE)
        token = replace(base, token_kind=kind, token_id=token_id or base.token_id, provenance=provenance)
        fact: JsonDict = {"fact_key": "claimed-fact"}
        async with harness.client(tenant="tenant-a", token=token) as client:
            if source_type is None:
                with pytest.raises(PlatformServiceError) as denied:
                    await client.upsert_cell(
                        cell_kind="fact", content="claimed", metadata=fact, source_type="synthesis"
                    )
                # Raised by the handler's producer check, past transport authentication.
                assert denied.value.details["upstream_error_code"] == "SECURITY_ERROR"
                assert await harness.storage.query_cells(tenant_id="tenant-a") == []
                return
            result = await client.upsert_cell(
                cell_kind="fact", content="claimed", metadata=fact, source_type=source_type
            )
    assert result["source_type"] == source_type


async def test_upsert_rejects_tenant_spoof_before_mutation() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE) as client:
            with pytest.raises(PlatformServiceError):
                await client.upsert_cell(cell_kind="fact", content="foreign tenant", tenant_id="tenant-b")
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []
        assert await harness.storage.query_cells(tenant_id="tenant-b") == []


async def test_upsert_rejects_user_spoof_before_mutation() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, user_id="owner-a") as client:
            with pytest.raises(PlatformServiceError):
                await client.upsert_cell(cell_kind="fact", content="foreign user", user_id="owner-b")
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []


async def test_test_tenant_rejects_personal_and_financial_content_before_mutation() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, tenant_id="_test") as client:
            for content in ("Contact person@example.org", "card 4111 1111 1111 1111"):
                with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                    await client.upsert_cell(cell_kind="fact", content=content)
        assert await harness.storage.query_cells(tenant_id="_test") == []


async def test_system_tenant_denies_non_platform_identity_and_persists_platform_state() -> None:
    async with knowledge_harness() as harness:
        async with knowledge_client(harness, Permissions.BRAIN_WRITE, tenant_id="_system") as client:
            with pytest.raises(PlatformServiceError) as denied:
                await client.upsert_cell(cell_kind="config", content="non-platform state")
            assert "PERMISSION_DENIED" in denied.value.message
            assert denied.value.details["upstream_service"] == "Brain"
            assert denied.value.details["upstream_rpc"] == "UpsertCell"
            assert denied.value.details["upstream_error_code"] == "SECURITY_ERROR"
        async with knowledge_client(
            harness,
            Permissions.BRAIN_WRITE,
            tenant_id="_system",
            service_token_id="config-brain-service",
            user_namespace="system",
        ) as client:
            result = await client.upsert_cell(cell_kind="config", content="platform state", source_type="config")
        [stored] = await harness.storage.query_cells(tenant_id="_system")
    assert stored["id"] == result["id"]
    assert stored["cell_kind"] == "config"
    assert stored["source_type"] == "config"
    assert stored["content"] == "platform state"


async def test_delete_parser_rejects_before_mutation() -> None:
    async with knowledge_harness() as harness, harness.stub() as stub:
        with pytest.raises(grpc.aio.AioRpcError) as error:
            await stub.DeleteDocument(
                ContextUnit(payload={}).to_protobuf(contextunit_pb2),
                metadata=knowledge_metadata(harness, Permissions.BRAIN_WRITE),
            )
        assert error.value.code() is grpc.StatusCode.INVALID_ARGUMENT
        assert await harness.storage.query_cells(tenant_id="tenant-a") == []
