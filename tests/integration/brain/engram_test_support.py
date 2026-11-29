"""Public local fixtures for real Engram transport and process tests."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Literal
from uuid import UUID, uuid4

import grpc
from contextunity.brain.core.config import BrainConfig, EmbeddingProviderConfig, PostgresConfig
from contextunity.brain.core.config.main import EngramsConfig
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.storage.contracts import BrainStorageProtocol
from contextunity.core import ContextToken, brain_pb2_grpc
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.cell_edges import (
    CellEdgeEvidenceRef,
    CellEdgeReviewInput,
    CellEdgeRevisionContent,
    CellEdgeRevisionRef,
    CellRelation,
    CreateCellEdgeMutation,
    CreateCellEdgesInput,
    ExecutionTraceArtifactCellEdgeEvidenceRef,
    ReviseCellEdgeMutation,
    ReviseCellEdgesInput,
    cell_edge_revision_content_hash,
)
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
)
from contextunity.core.config import SharedSecurityConfig
from contextunity.core.config.models import RedisConfig
from contextunity.core.engrams import (
    EngramCommand,
    EngramDebugCaseEvidenceRef,
    EngramEvidenceRef,
    EngramEvidenceUuidRef,
    EngramKind,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactIdentity,
    ExecutionTraceArtifactRef,
)
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils.serialization import serialize_token
from contextunity.core.tokens import ProjectBound, TokenBuilder

PLATFORM_SECRET = "engram-curation-inproc-secret"
TENANT_ID = "tenant-a"
USER_ID = "user-a"
UnavailableEvidenceKind = Literal[
    "brain_synapse",
    "final_verdict",
    "execution_trace",
    "debug_case",
    "execution_trace_artifact",
]
UNAVAILABLE_EVIDENCE_KINDS: tuple[UnavailableEvidenceKind, ...] = (
    "brain_synapse",
    "final_verdict",
    "execution_trace",
    "debug_case",
    "execution_trace_artifact",
)


def unavailable_evidence(kind: UnavailableEvidenceKind) -> EngramEvidenceRef:
    """Build one valid, content-free reference whose owner does not exist."""
    if kind in ("brain_synapse", "final_verdict", "execution_trace"):
        return EngramEvidenceUuidRef(kind=kind, id=uuid4())
    if kind == "debug_case":
        return EngramDebugCaseEvidenceRef(kind=kind, id=uuid4(), occurrence_id=uuid4())
    return ExecutionTraceArtifactCellEdgeEvidenceRef(
        kind="execution_trace_artifact",
        artifact_ref=ExecutionTraceArtifactRef(
            artifact_id=uuid4(),
            identity=ExecutionTraceArtifactIdentity(
                tenant_id=TENANT_ID,
                project_id="platform",
                user_id=USER_ID,
                trace_id=uuid4(),
                graph_run_id=uuid4(),
                invocation_id=uuid4(),
                provider_attempt_id=uuid4(),
                artifact_kind="model_io",
            ),
            capture_state="redacted",
            storage_state="purged",
            request_bytes=0,
            response_bytes=0,
        ),
    )


@dataclass(frozen=True)
class SourceCellFixture:
    """Public metadata for one real canonical source member."""

    source: CellSourceRef
    source_id: UUID
    revision_id: UUID
    cell_id: UUID
    scope_path: str | None
    tenant_id: str
    user_id: str | None


@dataclass(frozen=True)
class EdgeFixture:
    """Public identity for one real current CellEdge revision."""

    edge_id: UUID
    revision_id: UUID
    content_hash: str
    source_cell_id: UUID
    target_cell_id: UUID

    tenant_id: str

    def evidence_ref(self) -> CellEdgeRevisionRef:
        """Return the exact evidence model used by Engram proposals."""
        return CellEdgeRevisionRef(edge_id=self.edge_id, revision_id=self.revision_id, content_hash=self.content_hash)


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


async def source_cell_id(store: BrainStorageProtocol) -> UUID:
    """Create a current user-private source and return its manifest-owned Cell."""
    return (await source_cell(store)).cell_id


async def source_cell(
    store: BrainStorageProtocol,
    *,
    tenant_id: str = TENANT_ID,
    user_id: str | None = USER_ID,
    source_key: str | None = None,
    scope_path: str | None = "tenant_a.engrams",
    visibility: Literal["user", "tenant"] = "user",
) -> SourceCellFixture:
    """Create one current source through the public lifecycle boundary."""
    key = source_key or f"engram-source-{uuid4().hex}"
    source_ref = CellSourceRef(
        source_key=key,
        source_uri=f"source://{key}",
        kind="knowledge",
    )
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=tenant_id, user_id=user_id),
            expected_revision_id=None,
            source=source_ref,
            scope_path=scope_path,
            visibility=visibility,
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source:1",
                    search_text="operator-approved source material",
                    title="engram-source.md",
                    payload={"filename": "engram-source.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=tenant_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
    )
    return SourceCellFixture(
        source=source_ref,
        source_id=source.source_id,
        revision_id=source.revision_id,
        cell_id=snapshot.members[0].manifest_cell_id,
        scope_path=scope_path,
        tenant_id=tenant_id,
        user_id=user_id,
    )


async def advance_source_cell(store: BrainStorageProtocol, fixture: SourceCellFixture) -> SourceCellFixture:
    """Advance a canonical source head through the public source command."""
    source = await store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=fixture.tenant_id, user_id=fixture.user_id),
            expected_revision_id=fixture.revision_id,
            source=fixture.source,
            scope_path=fixture.scope_path,
            visibility="user" if fixture.user_id is not None else "tenant",
            normalization_profile=NormalizationProfile(profile_id="knowledge", profile_version="1.0.0"),
            records=(
                CellSourceRecord(
                    record_key="source:replacement",
                    search_text="replacement source material",
                    title="replacement.md",
                    payload={"filename": "replacement.md"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    snapshot = await store.read_immutable_source_revision(
        tenant_id=fixture.tenant_id,
        source_id=source.source_id,
        source_revision_id=source.revision_id,
    )
    return SourceCellFixture(
        source=fixture.source,
        source_id=source.source_id,
        revision_id=source.revision_id,
        cell_id=snapshot.members[0].manifest_cell_id,
        scope_path=fixture.scope_path,
        tenant_id=fixture.tenant_id,
        user_id=fixture.user_id,
    )


async def delete_source_cell(store: BrainStorageProtocol, fixture: SourceCellFixture) -> None:
    """Delete a canonical source through the public lifecycle boundary."""
    await store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=CellSourceSubject(tenant_id=fixture.tenant_id, user_id=fixture.user_id),
            source=fixture.source,
            scope_path=fixture.scope_path,
            expected_revision_id=fixture.revision_id,
        ),
        producer_source_type="manual",
    )


async def create_edge(
    store: BrainStorageProtocol,
    *,
    tenant_id: str,
    source_cell_id: UUID,
    target_cell_id: UUID,
    review_ref: CellEdgeEvidenceRef | None = None,
) -> EdgeFixture:
    """Create one real CellEdge and return its exact immutable revision ref."""
    review = CellEdgeReviewInput(
        review_state="reviewed" if review_ref is not None else "not_required",
        review_ref=review_ref,
    )
    content = CellEdgeRevisionContent(
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.5,
        evidence_refs=(),
        review=review,
        origin="api",
    )
    result = await store.create_cell_edges(
        tenant_id=tenant_id,
        user_id=None,
        project_id="platform",
        request=CreateCellEdgesInput(
            tenant_id=tenant_id,
            mutations=(
                CreateCellEdgeMutation(
                    command_id=uuid4(),
                    source_cell_id=source_cell_id,
                    target_cell_id=target_cell_id,
                    relation=CellRelation.SUPPORTS,
                    weight=0.5,
                    evidence_refs=(),
                    review=review,
                ),
            ),
        ),
    )
    edge = result.items[0].edge
    assert edge is not None
    return EdgeFixture(
        edge_id=edge.edge_id,
        revision_id=edge.revision_id,
        content_hash=cell_edge_revision_content_hash(content),
        source_cell_id=source_cell_id,
        target_cell_id=target_cell_id,
        tenant_id=tenant_id,
    )


async def advance_edge(store: BrainStorageProtocol, fixture: EdgeFixture) -> EdgeFixture:
    """Advance a CellEdge head through the public revision boundary."""
    result = await store.revise_cell_edges(
        tenant_id=fixture.tenant_id,
        user_id=None,
        project_id="platform",
        allowed_relations=tuple(CellRelation),
        request=ReviseCellEdgesInput(
            tenant_id=fixture.tenant_id,
            mutations=(
                ReviseCellEdgeMutation(
                    command_id=uuid4(),
                    edge_id=fixture.edge_id,
                    expected_revision_id=fixture.revision_id,
                    weight=0.6,
                    evidence_refs=(),
                    review=CellEdgeReviewInput(review_state="not_required"),
                ),
            ),
        ),
    )
    edge = result.items[0].edge
    assert edge is not None
    content = CellEdgeRevisionContent(
        source_cell_id=fixture.source_cell_id,
        target_cell_id=fixture.target_cell_id,
        relation=CellRelation.SUPPORTS,
        weight=0.6,
        evidence_refs=(),
        review=CellEdgeReviewInput(review_state="not_required"),
        origin="api",
    )
    return EdgeFixture(
        edge_id=edge.edge_id,
        revision_id=edge.revision_id,
        content_hash=cell_edge_revision_content_hash(content),
        source_cell_id=fixture.source_cell_id,
        target_cell_id=fixture.target_cell_id,
        tenant_id=fixture.tenant_id,
    )


def engram_command(
    cell_id: UUID, *, operation_id: UUID | None = None, markdown: str = "# Curated runbook"
) -> EngramCommand:
    """Build one valid public Engram command against the current source Cell."""
    return EngramCommand(
        operation_id=operation_id or uuid4(),
        markdown=markdown,
        kind=EngramKind.RUNBOOK,
        linked_cell_ids=(cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=cell_id),),
        submitted_confidence=0.8,
    )


def brain_service(store: BrainStorageProtocol) -> BrainService:
    """Compose production BrainService with deterministic local embeddings."""
    return BrainService(storage=store, embedder=DeterministicEmbedder())


__all__ = (
    "PLATFORM_SECRET",
    "TENANT_ID",
    "USER_ID",
    "build_test_token",
    "brain_client",
    "brain_server",
    "brain_service",
    "advance_edge",
    "advance_source_cell",
    "create_edge",
    "delete_source_cell",
    "engram_command",
    "engram_config",
    "serialized_test_token",
    "source_cell",
    "source_cell_id",
    "UNAVAILABLE_EVIDENCE_KINDS",
    "UnavailableEvidenceKind",
    "unavailable_evidence",
)
