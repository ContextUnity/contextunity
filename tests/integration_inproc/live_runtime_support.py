"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
from contextunity.core.types import JsonDict, is_json_dict

if TYPE_CHECKING:
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from contextunity.core.sdk import BrainClient
    from contextunity.core.tokens import ContextToken

_PLATFORM_SECRET = os.environ.get("CU_PLATFORM_SECRET", "")
_ENABLED = os.environ.get("CU_COMPOSE_E2E") == "1" and bool(_PLATFORM_SECRET)
_REAL_LLM_ENABLED = _ENABLED and os.environ.get("CU_CP3_REAL_LLM") == "1"
_PROJECT_ID = "phase3-evidence"
_PROJECT_TENANT = "phase3-evidence"
_BRAIN_URL = os.environ.get("CU_BRAIN_GRPC_URL", "brain:50051")
_WORKER_URL = os.environ.get("CU_WORKER_GRPC_URL", "worker:50052")
_MCP_URL = os.environ.get("CU_FORGE_MCP_URL", "http://forge-mcp:8301/mcp")

__all__ = [
    "_BRAIN_URL",
    "_ENABLED",
    "_MCP_URL",
    "_PLATFORM_SECRET",
    "_PROJECT_ID",
    "_PROJECT_TENANT",
    "_REAL_LLM_ENABLED",
    "_WORKER_URL",
    "_brain_client",
    "_enqueue",
    "_p95",
    "_postgres_brain_store",
    "_run_command",
    "_run_router_auto_extract",
    "_seed_cell",
    "_status",
    "_token",
    "_wait_workflow_completed",
]


def _p95(samples: list[float]) -> float:
    """Return nearest-rank p95 milliseconds for a non-empty sample."""
    ordered = sorted(samples)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def _token(
    *,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    user_id: str | None = None,
) -> ContextToken:
    """Mint a test-only HMAC token accepted by the explicitly configured stack."""
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import TokenBuilder

    set_signing_backend(HmacBackend(_PROJECT_ID, _PLATFORM_SECRET))
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=tenants,
        user_id=user_id,
        ttl_s=300.0,
        agent_id="compose-evidence",
    )


@asynccontextmanager
async def _brain_client(permissions: tuple[str, ...], tenants: tuple[str, ...]) -> AsyncGenerator[BrainClient]:
    """Open a real Brain SDK client against the Compose service."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=_BRAIN_URL, token=_token(permissions=permissions, tenants=tenants))
    try:
        yield client
    finally:
        await client.close()


@asynccontextmanager
async def _postgres_brain_store(*, dsn: str, schema: str) -> AsyncGenerator[PostgresBrainStore]:
    """Migrated disposable Postgres Brain store; drop the ephemeral schema on exit."""
    from contextunity.brain.storage.postgres import PostgresBrainStore
    from psycopg import AsyncConnection, sql

    store = PostgresBrainStore(
        dsn=dsn,
        schema=schema,
        pool_min_size=1,
        pool_max_size=1,
    )
    try:
        await store.ensure_schema()
        yield store
    finally:
        try:
            await store.close()
        finally:
            admin = await AsyncConnection.connect(dsn, autocommit=True)
            try:
                _ = await admin.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
            finally:
                await admin.close()


async def _seed_cell(
    *,
    tenant_id: str,
    source_type: str,
    content: str,
    source_path: str,
) -> JsonDict:
    """Create a unique canonical cell through the public Brain SDK."""
    from contextunity.core.braincell_identity import braincell_identity_input, canonical_braincell_content_hash

    metadata: JsonDict = {"source_path": source_path}
    cell_kind = "documentation" if tenant_id == "_doc" else "fact"
    content_hash = canonical_braincell_content_hash(
        identity=braincell_identity_input(source_type=source_type, metadata=metadata),
        tenant_id=tenant_id,
        user_id=None,
        cell_kind=cell_kind,
        content=content,
    )
    permissions = ("brain:read", "brain:write", "docs:read", "docs:write", "admin:read")
    async with _brain_client(permissions, (tenant_id,)) as client:
        result = await client.upsert_cell(
            tenant_id=tenant_id,
            cell_id=str(uuid4()),
            cell_kind=cell_kind,
            content=content,
            content_hash=content_hash,
            source_type=source_type,
            metadata=metadata,
            visibility="tenant",
        )
    if not is_json_dict(result):
        pytest.fail("Brain upsert_cell did not return a JSON object")
    return result


async def _status(*, tenant_id: str, cell: Mapping[str, object]) -> JsonDict:
    """Read the canonical embedding status over Brain gRPC."""
    from contextunity.core.sdk.payload import get_required_str

    cell_id = get_required_str(cell, "id", label="cell.id")
    content_hash = get_required_str(cell, "content_hash", label="cell.content_hash")
    permissions = ("brain:read", "docs:read") if tenant_id == "_doc" else ("brain:read",)
    async with _brain_client(permissions, (tenant_id,)) as client:
        status = await client.get_cell_embedding_status(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=content_hash,
        )
    if not is_json_dict(status):
        pytest.fail("Brain get_cell_embedding_status did not return a JSON object")
    return status


async def _enqueue(*, tenant_id: str, cell: Mapping[str, object]) -> JsonDict:
    """Enqueue one existing cell through the public producer contract."""
    from contextunity.core.sdk.payload import get_required_str

    cell_id = get_required_str(cell, "id", label="cell.id")
    content_hash = get_required_str(cell, "content_hash", label="cell.content_hash")
    async with _brain_client(("brain:write",), (tenant_id,)) as client:
        accepted = await client.enqueue_cell_embedding(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=content_hash,
        )
    if not is_json_dict(accepted):
        pytest.fail("Brain enqueue_cell_embedding did not return a JSON object")
    return accepted


async def _run_router_auto_extract() -> JsonDict:
    """Execute the Router production caller against the live Brain service."""
    from contextunity.core.sdk import BrainClient
    from contextunity.core.sdk.conversation import ConversationRecordRef, conversation_source_hash
    from contextunity.router.core.config import get_core_config
    from contextunity.router.cortex.memory.auto_extract import run_auto_extract
    from contextunity.router.cortex.memory.auto_extract_contracts import (
        AutoExtractJob,
        AutoExtractResult,
        ConversationMessage,
        compute_conversation_hash,
    )
    from contextunity.router.cortex.memory.auto_extract_policy import ResolvedAutoExtractPolicy

    content = f"A durable project fact {uuid4().hex}"
    user_id = "phase3-evidence-user"
    conversation_record_id = f"conversation-{uuid4().hex}"
    messages = [ConversationMessage(role="user", content=content)]
    record_id = uuid4()
    job = AutoExtractJob(
        tenant_id=_PROJECT_TENANT,
        user_id=user_id,
        session_id="phase3-evidence-session",
        graph_run_id=UUID("00000000-0000-4000-8000-000000000001"),
        conversation_record_ref=ConversationRecordRef(
            record_id=record_id,
            tenant_id=_PROJECT_TENANT,
            source_hash=conversation_source_hash(conversation_record_id),
            idempotency_key=conversation_record_id,
        ),
        messages=messages,
        conversation_hash=compute_conversation_hash(messages),
    )
    configured = get_core_config()
    extraction_model = configured.memory.auto_extract.extraction_model.strip() or configured.models.default_llm
    policy = ResolvedAutoExtractPolicy(
        enabled=True,
        graph_completion_enabled=True,
        graph_completion_hash_dedup=True,
        user_message_enabled=True,
        user_message_cooldown_seconds=0,
        min_messages=1,
        max_facts_per_extraction=1,
        max_cost_usd=configured.memory.auto_extract.max_cost_usd,
        confidence_threshold=0.6,
        extraction_model=extraction_model,
        coordination_lease_seconds=30,
    )

    permissions = ("brain:read", "brain:write", "memory:write")
    router_token = _token(
        permissions=permissions,
        tenants=(_PROJECT_TENANT,),
        user_id=user_id,
    )
    client = BrainClient(host=_BRAIN_URL, token=router_token)
    try:
        result: AutoExtractResult = {
            "accepted": 0,
            "reason": "not_started",
        }
        for attempt in range(3):
            result = await run_auto_extract(
                job,
                access_token=router_token,
                policy=policy,
                brain_client=client,
            )
            if result["accepted"] == 1:
                break
            if result.get("reason") != "braincell_write_failed":
                pytest.fail(f"auto-extract rejected live input: {result}")
            await asyncio.sleep(0.25 * (attempt + 1))
        else:
            pytest.fail(f"auto-extract BrainCell write did not recover: {result}")
        cells = await client.query_cells(
            tenant_id=_PROJECT_TENANT,
            source_type="auto_extract",
            metadata_filter={"conversation_hash": job.conversation_hash},
            limit=1,
            user_id=user_id,
        )
    finally:
        await client.close()
    assert len(cells) == 1
    cell = cells[0]
    if not is_json_dict(cell):
        pytest.fail("auto-extract query_cells did not return a JSON object")
    assert cell.get("source_ref") == str(record_id)
    return cell


async def _wait_workflow_completed(
    *,
    host: str,
    token: ContextToken,
    workflow_id: str,
    timeout_s: float = 60.0,
) -> JsonDict:
    """Poll Worker get_task_status until completed or the asserted deadline."""
    from contextunity.core.sdk import WorkerClient

    deadline = time.monotonic() + timeout_s
    worker = WorkerClient(host=host, token=token)
    try:
        while True:
            result = await worker.get_task_status(workflow_id)
            if not is_json_dict(result):
                pytest.fail("Worker get_task_status did not return a JSON object")
            if result.get("status") == "completed":
                return result
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                pytest.fail(f"Temporal embedding workflow did not complete within {timeout_s} seconds")
            await asyncio.sleep(min(1.0, remaining))
    finally:
        await worker.close()


async def _run_command(*args: str, env: dict[str, str]) -> JsonDict:
    """Run a real installed CLI command and parse its JSON report."""
    process = await asyncio.create_subprocess_exec(
        *args,
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=180.0)
    except TimeoutError:
        process.kill()
        await process.wait()
        pytest.fail(f"command timed out after 180 seconds: {' '.join(args)}")
    assert process.returncode == 0, stderr.decode("utf-8", errors="replace")
    payload = json.loads(stdout.decode("utf-8"))
    if not is_json_dict(payload):
        pytest.fail(f"command JSON was not an object: {' '.join(args)}")
    return payload
