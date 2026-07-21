"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient

_PLATFORM_SECRET = os.environ.get("CU_PLATFORM_SECRET", "")
_ENABLED = os.environ.get("CU_COMPOSE_E2E") == "1" and bool(_PLATFORM_SECRET)
_REAL_LLM_ENABLED = _ENABLED and os.environ.get("CU_CP3_REAL_LLM") == "1"
_PROJECT_ID = "phase3-evidence"
_PROJECT_TENANT = "phase3-evidence"
_BRAIN_URL = os.environ.get("CU_BRAIN_GRPC_URL", "brain:50051")
_WORKER_URL = os.environ.get("CU_WORKER_GRPC_URL", "worker:50052")
_MCP_URL = os.environ.get("CU_FORGE_MCP_URL", "http://forge-mcp:8301/mcp")


def _p95(samples: list[float]) -> float:
    """Return nearest-rank p95 milliseconds for a non-empty sample."""
    ordered = sorted(samples)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def _token(
    *,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    user_id: str | None = None,
):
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
async def _brain_client(permissions: tuple[str, ...], tenants: tuple[str, ...]) -> AsyncIterator[BrainClient]:
    """Open a real Brain SDK client against the Compose service."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=_BRAIN_URL, token=_token(permissions=permissions, tenants=tenants))
    try:
        yield client
    finally:
        await client.close()


async def _seed_cell(
    *,
    tenant_id: str,
    source_type: str,
    content: str,
    source_path: str,
) -> dict[str, object]:
    """Create a unique canonical cell through the public Brain SDK."""
    permissions = ("brain:read", "brain:write", "docs:read", "docs:write", "admin:read")
    async with _brain_client(permissions, (tenant_id,)) as client:
        result = await client.upsert_cell(
            tenant_id=tenant_id,
            cell_id=str(uuid4()),
            cell_kind="documentation" if tenant_id == "_doc" else "fact",
            content=content,
            content_hash=f"sha256:{uuid4().hex}",
            source_type=source_type,
            metadata={"source_path": source_path},
            visibility="internal" if tenant_id == "_doc" else "tenant",
        )
    return dict(result)


async def _status(*, tenant_id: str, cell: dict[str, object]) -> dict[str, object]:
    """Read the canonical embedding status over Brain gRPC."""
    cell_id = cell.get("id")
    content_hash = cell.get("content_hash")
    assert isinstance(cell_id, str)
    assert isinstance(content_hash, str)
    permissions = ("brain:read", "docs:read") if tenant_id == "_doc" else ("brain:read",)
    async with _brain_client(permissions, (tenant_id,)) as client:
        return dict(
            await client.get_cell_embedding_status(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=content_hash,
            )
        )


async def _enqueue(*, tenant_id: str, cell: dict[str, object]) -> dict[str, object]:
    """Enqueue one existing cell through the public producer contract."""
    cell_id = cell.get("id")
    content_hash = cell.get("content_hash")
    assert isinstance(cell_id, str)
    assert isinstance(content_hash, str)
    async with _brain_client(("brain:write",), (tenant_id,)) as client:
        return dict(
            await client.enqueue_cell_embedding(
                tenant_id=tenant_id,
                cell_id=cell_id,
                content_hash=content_hash,
            )
        )


async def _run_router_auto_extract() -> dict[str, object]:
    """Execute the Router production caller against the live Brain service."""
    from contextunity.router.cortex.memory.auto_extract import run_auto_extract
    from contextunity.router.cortex.memory.auto_extract_contracts import (
        AutoExtractJob,
        ConversationMessage,
        compute_conversation_hash,
    )
    from contextunity.router.cortex.memory.auto_extract_policy import ResolvedAutoExtractPolicy

    content = f"A durable project fact {uuid4().hex}"
    user_id = "phase3-evidence-user"
    conversation_record_id = f"conversation-{uuid4().hex}"
    messages = [ConversationMessage(role="user", content=content)]
    job = AutoExtractJob(
        tenant_id=_PROJECT_TENANT,
        user_id=user_id,
        session_id="phase3-evidence-session",
        graph_run_id="phase3-evidence-run",
        conversation_record_id=conversation_record_id,
        messages=messages,
        conversation_hash=compute_conversation_hash(messages),
    )
    from contextunity.router.core.config import get_core_config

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
    )

    permissions = ("brain:read", "brain:write", "memory:write")
    router_token = _token(
        permissions=permissions,
        tenants=(_PROJECT_TENANT,),
        user_id=user_id,
    )
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=_BRAIN_URL, token=router_token)
    try:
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
    assert cells[0].get("source_ref") == conversation_record_id
    return dict(cells[0])


async def _run_command(*args: str, env: dict[str, str]) -> dict[str, object]:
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
    assert isinstance(payload, dict)
    return payload
