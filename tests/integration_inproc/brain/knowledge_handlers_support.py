"""Shared harness, principal, and command builders for knowledge-handler transport tests."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from dataclasses import replace

from contextunity.brain.core.config import SourceLifecycleConfig, get_core_config
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import BrainClient, ContextToken
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.search_cells import CellVisibility
from contextunity.core.tokens import TokenKind, new_token_id

from tests.integration_inproc.brain.harness import BrainHarness


def knowledge_harness(
    *, storage: SqliteBrainStore | None = None, purge_enabled: bool = True, search_enabled: bool = True
) -> BrainHarness:
    """Build a Brain harness with explicit source-purge and search gates."""
    base = get_core_config()
    config = base.model_copy(
        update={
            "source_lifecycle": SourceLifecycleConfig(purge_enabled=purge_enabled),
            "search_cells": base.search_cells.model_copy(update={"enabled": search_enabled}),
        }
    )
    return BrainHarness(config=config, storage=storage)


def knowledge_token(
    harness: BrainHarness,
    *permissions: str,
    tenant_id: str | None = "tenant-a",
    user_id: str | None = None,
    service_token_id: str | None = None,
    user_namespace: str = "default",
) -> ContextToken:
    """Mint a platform-project token, or a service token when a service identity is named."""
    token = harness.token(tenant=tenant_id, permissions=permissions, project_id="platform", user_id=user_id)
    token = replace(token, user_namespace=user_namespace)
    if service_token_id is None:
        return token
    return replace(
        token,
        token_id=new_token_id(),
        token_kind=TokenKind.SERVICE,
        provenance=(f"service:{service_token_id}",),
    )


def knowledge_client(
    harness: BrainHarness,
    *permissions: str,
    tenant_id: str | None = "tenant-a",
    user_id: str | None = None,
    service_token_id: str | None = None,
    user_namespace: str = "default",
) -> AbstractAsyncContextManager[BrainClient]:
    """Open an SDK client for one platform-project principal."""
    token = knowledge_token(
        harness,
        *permissions,
        tenant_id=tenant_id,
        user_id=user_id,
        service_token_id=service_token_id,
        user_namespace=user_namespace,
    )
    return harness.client(tenant=tenant_id, token=token)


def knowledge_metadata(harness: BrainHarness, *permissions: str) -> GrpcMetadata:
    """Sign raw-stub metadata for the default platform-project principal."""
    return harness.metadata(knowledge_token(harness, *permissions))


async def seed_subject_cells(harness: BrainHarness) -> None:
    """Store one null-owner cell and one tenant-visible and one private cell of user-a."""
    cells: tuple[tuple[str, str | None, CellVisibility], ...] = (
        ("owner-null", None, "tenant"),
        ("owner-a-tenant", "user-a", "tenant"),
        ("owner-a-private", "user-a", "private"),
    )
    for cell_id, user_id, visibility in cells:
        await harness.storage.upsert_cell(
            tenant_id="tenant-a",
            cell_id=cell_id,
            user_id=user_id,
            cell_kind="fact",
            content=f"{cell_id} cell",
            visibility=visibility,
        )


def source_command(*, tenant_id: str = "tenant-a", expected_revision_id: str | None = None) -> dict[str, object]:
    """Return one mutable wire command creating a single-record knowledge source."""
    return {
        "schema": "contextunity.cell-source-command/v1",
        "operation_id": "44444444-4444-4444-8444-444444444444",
        "subject": {"tenant_id": tenant_id, "user_id": None},
        "expected_revision_id": expected_revision_id,
        "reactivate_deleted": False,
        "source": {
            "source_key": "document-1",
            "source_uri": "source://document-1",
            "kind": "knowledge",
        },
        "scope_path": "tenant_a.documents",
        "visibility": "tenant",
        "normalization_profile": {"profile_id": "knowledge", "profile_version": "1.0.0"},
        "records": [
            {
                "record_key": "root",
                "search_text": "bounded document",
                "title": "test.md",
                "payload": {"filename": "test.md"},
            }
        ],
    }
