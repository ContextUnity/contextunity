"""Live PostgreSQL source-purge policy contracts."""

from __future__ import annotations

from uuid import uuid4

import grpc
import pytest
from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.core.config.main import BrainConfig, SourceLifecycleConfig
from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.service.embeddings import DeterministicEmbedder
from contextunity.brain.service.interceptors import BrainPermissionInterceptor
from contextunity.brain.source_lifecycle import PurgeDecision, SourceLifecycleUseCase
from contextunity.brain.storage.postgres import PostgresBrainStore
from contextunity.brain.storage.postgres.store.helpers import fetch_all
from contextunity.core import brain_pb2_grpc, contextunit_pb2
from contextunity.core.cell_source import (
    CellSourceCommand,
    CellSourceRecord,
    CellSourceRef,
    CellSourceSubject,
    DeleteCellSourceCommand,
    NormalizationProfile,
    decode_cell_source_result_from_contextunit,
    encode_cell_source_command,
    encode_delete_cell_source_command,
)
from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk import ContextUnit
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import create_grpc_metadata_with_token
from contextunity.core.tokens import ContextToken

pytestmark = [pytest.mark.integration, pytest.mark.integration_live]


@pytest.mark.asyncio
async def test_postgres_purge_dependency_limit_counts_hidden_deleted_source_cells(
    postgres_store: PostgresBrainStore,
) -> None:
    """Purge accounting sees non-current Cells that its authorized delete can erase."""
    tenant_id = f"purge-dependency-bound-{uuid4().hex}"
    source = CellSourceRef(
        source_key="purge-dependency-bound",
        source_uri="source://purge-dependency-bound",
        kind="knowledge",
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    created = await postgres_store.apply_cell_source_command(
        command=CellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            expected_revision_id=None,
            source=source,
            scope_path="purge.dependency_bound",
            visibility="tenant",
            normalization_profile=profile,
            records=(
                CellSourceRecord(
                    record_key="root",
                    search_text="dependency-bound source record",
                    title="purge-bound.txt",
                    payload={"filename": "purge-bound.txt"},
                ),
            ),
        ),
        producer_source_type="manual",
    )
    deleted = await postgres_store.delete_cell_source(
        command=DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            scope_path="purge.dependency_bound",
            expected_revision_id=created.revision_id,
        ),
        producer_source_type="manual",
    )

    class AllowPurge:
        async def decide(
            self,
            *,
            command: DeleteCellSourceCommand,
            producer_source_type: str,
        ) -> PurgeDecision:
            del command, producer_source_type
            return "allow"

    set_core_config(
        BrainConfig(
            source_lifecycle=SourceLifecycleConfig(
                purge_enabled=True,
                max_dependency_rows=3,
            )
        )
    )
    try:
        with pytest.raises(BrainValidationError, match="dependency bound"):
            await SourceLifecycleUseCase(
                postgres_store,
                purge_policy=AllowPurge(),
            ).delete(
                command=DeleteCellSourceCommand(
                    operation_id=uuid4(),
                    subject=subject,
                    source=source,
                    scope_path="purge.dependency_bound",
                    expected_revision_id=deleted.revision_id,
                    purge=True,
                ),
                producer_source_type="manual",
            )
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_postgres_production_handler_reaches_policy_authorized_purge(
    postgres_store: PostgresBrainStore,
) -> None:
    """Deliberate mutation proof: the public RPC physically purges durable rows."""
    tenant_id = f"postgres-handler-purge-{uuid4().hex}"
    source = CellSourceRef(
        source_key="handler-authorized-purge",
        source_uri="source://handler-authorized-purge",
        kind="knowledge",
    )
    subject = CellSourceSubject(tenant_id=tenant_id)
    profile = NormalizationProfile(profile_id="knowledge", profile_version="1.0.0")
    secret = "postgres-handler-purge-secret"
    config = BrainConfig(
        local_mode=True,
        redis=RedisConfig(enabled=False),
        security=SharedSecurityConfig(platform_secret=secret),
        source_lifecycle=SourceLifecycleConfig(purge_enabled=True),
    )
    set_core_config(config)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(
        BrainService(postgres_store, embedder=DeterministicEmbedder(config.embeddings)),
        server,
    )
    port = server.add_insecure_port("127.0.0.1:0")
    assert port > 0
    await server.start()
    token = ContextToken(
        token_id="postgres-handler-purge-token",
        permissions=(Permissions.BRAIN_WRITE, Permissions.BRAIN_PURGE),
        allowed_tenants=(tenant_id,),
    )
    purge_command: DeleteCellSourceCommand | None = None
    source_id = None
    channel = grpc.aio.insecure_channel(f"127.0.0.1:{port}")
    stub = brain_pb2_grpc.BrainServiceStub(channel)
    metadata = create_grpc_metadata_with_token(token, backend=HmacBackend("test-project", secret))
    try:
        created_response = await stub.IngestDocument(
            ContextUnit(
                payload=encode_cell_source_command(
                    CellSourceCommand(
                        operation_id=uuid4(),
                        subject=subject,
                        expected_revision_id=None,
                        source=source,
                        scope_path="purge.handler",
                        visibility="tenant",
                        normalization_profile=profile,
                        records=(
                            CellSourceRecord(
                                record_key="root",
                                search_text="authorized handler purge source",
                                title="handler-purge.txt",
                                payload={"filename": "handler-purge.txt"},
                            ),
                        ),
                    )
                )
            ).to_protobuf(contextunit_pb2),
            metadata=metadata,
        )
        created = decode_cell_source_result_from_contextunit(ContextUnit.from_protobuf(created_response).payload)
        source_id = created.source_id
        purge_command = DeleteCellSourceCommand(
            operation_id=uuid4(),
            subject=subject,
            source=source,
            scope_path="purge.handler",
            expected_revision_id=created.revision_id,
            purge=True,
        )
        purged_response = await stub.DeleteDocument(
            ContextUnit(payload=encode_delete_cell_source_command(purge_command)).to_protobuf(contextunit_pb2),
            metadata=metadata,
        )
        purged = decode_cell_source_result_from_contextunit(ContextUnit.from_protobuf(purged_response).payload)
        assert (purged.outcome, purged.state, purged.source_id) == (
            "purged",
            "purged",
            source_id,
        )
        for stale_command in (
            purge_command,
            purge_command.model_copy(update={"operation_id": uuid4()}),
        ):
            with pytest.raises(grpc.aio.AioRpcError) as error:
                await stub.DeleteDocument(
                    ContextUnit(payload=encode_delete_cell_source_command(stale_command)).to_protobuf(contextunit_pb2),
                    metadata=metadata,
                )
            assert error.value.code() is grpc.StatusCode.ABORTED
    finally:
        await channel.close()
        await server.stop(0)
        reset_core_config()

    assert source_id is not None
    async with await postgres_store.tenant_connection(tenant_id) as connection:
        rows = await fetch_all(
            connection,
            """
            SELECT
                (SELECT COUNT(*)::integer FROM cell_sources
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS source_count,
                (SELECT COUNT(*)::integer FROM cell_source_revisions
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS revision_count,
                (SELECT COUNT(*)::integer FROM cell_source_revision_cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS manifest_count,
                (SELECT COUNT(*)::integer FROM cells
                 WHERE tenant_id = %(tenant_id)s AND source_id = %(source_id)s) AS cell_count
            """,
            {"tenant_id": tenant_id, "source_id": str(source_id)},
        )
    assert rows == [
        {
            "source_count": 0,
            "revision_count": 0,
            "manifest_count": 0,
            "cell_count": 0,
        }
    ]
