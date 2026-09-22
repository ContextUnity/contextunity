"""Opt-in Docker-network proof for Phase 3 service boundaries."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from contextunity.core.types import JsonDict, is_json_dict

if TYPE_CHECKING:
    from contextunity.core.sdk import BrainClient
    from contextunity.core.tokens import ContextToken

PLATFORM_SECRET = os.environ.get("CU_PLATFORM_SECRET", "")
COMPOSE_E2E_ENABLED = os.environ.get("CU_COMPOSE_E2E") == "1" and bool(PLATFORM_SECRET)
REAL_LLM_ENABLED = COMPOSE_E2E_ENABLED and os.environ.get("CU_CP3_REAL_LLM") == "1"
PROJECT_ID = "phase3-evidence"
PROJECT_TENANT = "phase3-evidence"
BRAIN_URL = os.environ.get("CU_BRAIN_GRPC_URL", "brain:50051")
WORKER_URL = os.environ.get("CU_WORKER_GRPC_URL", "worker:50052")
MCP_URL = os.environ.get("CU_FORGE_MCP_URL", "http://forge-mcp:8301/mcp")

__all__ = [
    "BRAIN_URL",
    "COMPOSE_E2E_ENABLED",
    "MCP_URL",
    "PLATFORM_SECRET",
    "PROJECT_ID",
    "PROJECT_TENANT",
    "REAL_LLM_ENABLED",
    "WORKER_URL",
    "brain_client",
    "enqueue_cell_embedding",
    "nearest_rank_p95",
    "run_command",
    "run_router_auto_extract",
    "seed_cell",
    "status_cell_embedding",
    "token",
    "wait_workflow_completed",
]


def nearest_rank_p95(samples: list[float]) -> float:
    """Return nearest-rank p95 milliseconds for a non-empty sample."""
    ordered = sorted(samples)
    return ordered[max(0, int(len(ordered) * 0.95) - 1)]


def token(
    *,
    permissions: tuple[str, ...],
    tenants: tuple[str, ...],
    user_id: str | None = None,
) -> ContextToken:
    """Mint a test-only HMAC token accepted by the explicitly configured stack."""
    from contextunity.core.signing import HmacBackend, set_signing_backend
    from contextunity.core.tokens import TokenBuilder

    set_signing_backend(HmacBackend(PROJECT_ID, PLATFORM_SECRET))
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        allowed_tenants=tenants,
        user_id=user_id,
        ttl_s=300.0,
        agent_id="compose-evidence",
    )


@asynccontextmanager
async def brain_client(permissions: tuple[str, ...], tenants: tuple[str, ...]) -> AsyncGenerator[BrainClient]:
    """Open a real Brain SDK client against the Compose service."""
    from contextunity.core.sdk import BrainClient

    client = BrainClient(host=BRAIN_URL, token=token(permissions=permissions, tenants=tenants))
    try:
        yield client
    finally:
        await client.close()


async def seed_cell(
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
    async with brain_client(permissions, (tenant_id,)) as client:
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


async def status_cell_embedding(*, tenant_id: str, cell: Mapping[str, object]) -> JsonDict:
    """Read the canonical embedding status over Brain gRPC."""
    from contextunity.core.sdk.payload import get_required_str

    cell_id = get_required_str(cell, "id", label="cell.id")
    content_hash = get_required_str(cell, "content_hash", label="cell.content_hash")
    permissions = ("brain:read", "docs:read") if tenant_id == "_doc" else ("brain:read",)
    async with brain_client(permissions, (tenant_id,)) as client:
        status = await client.get_cell_embedding_status(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=content_hash,
        )
    if not is_json_dict(status):
        pytest.fail("Brain get_cell_embedding_status did not return a JSON object")
    return status


async def enqueue_cell_embedding(*, tenant_id: str, cell: Mapping[str, object]) -> JsonDict:
    """Enqueue one existing cell through the public producer contract."""
    from contextunity.core.sdk.payload import get_required_str

    cell_id = get_required_str(cell, "id", label="cell.id")
    content_hash = get_required_str(cell, "content_hash", label="cell.content_hash")
    async with brain_client(("brain:write",), (tenant_id,)) as client:
        accepted = await client.enqueue_cell_embedding(
            tenant_id=tenant_id,
            cell_id=cell_id,
            content_hash=content_hash,
        )
    if not is_json_dict(accepted):
        pytest.fail("Brain enqueue_cell_embedding did not return a JSON object")
    return accepted


async def run_router_auto_extract() -> JsonDict:
    """Schedule extraction through the public Router user-turn composition seam."""
    from contextunity.core.sdk import BrainClient
    from contextunity.router.cortex.memory.auto_extract import (
        drain_auto_extract_background_tasks,
        maybe_schedule_auto_extract_on_user_turn,
    )
    from contextunity.router.cortex.memory.auto_extract_contracts import (
        ConversationMessage,
        compute_conversation_hash,
    )
    from contextunity.router.cortex.types import GraphState
    from langchain_core.messages import HumanMessage

    content = f"A durable project fact {uuid4().hex}"
    user_id = "phase3-evidence-user"
    messages = [ConversationMessage(role="user", content=content)]

    permissions = ("brain:read", "brain:write", "memory:write")
    router_token = token(
        permissions=permissions,
        tenants=(PROJECT_TENANT,),
        user_id=user_id,
    )
    client = BrainClient(host=BRAIN_URL, token=router_token)
    try:
        state: GraphState = {
            "messages": [HumanMessage(content=content)],
            "metadata": {},
            "tenant_id": PROJECT_TENANT,
            "session_id": "phase3-evidence-session",
            "platform": "compose-evidence",
            "access_token": router_token,
            "iteration": 0,
            "max_iterations": 1,
            "allowed_tools": [],
            "denied_tools": [],
            "trace_id": str(uuid4()),
            "_start_ts": 0.0,
            "final_output": {},
            "structured_output": "",
            "intermediate_results": {},
            "_last_node": "",
            "_raw_output": "",
            "dynamic": {},
            "__token__": router_token,
        }
        maybe_schedule_auto_extract_on_user_turn(state=state)
        await drain_auto_extract_background_tasks()
        cells = await client.query_cells(
            tenant_id=PROJECT_TENANT,
            source_type="auto_extract",
            metadata_filter={"conversation_hash": compute_conversation_hash(messages)},
            limit=1,
            user_id=user_id,
        )
    finally:
        await client.close()
    assert len(cells) == 1
    cell = cells[0]
    if not is_json_dict(cell):
        pytest.fail("auto-extract query_cells did not return a JSON object")
    return cell


async def wait_workflow_completed(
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


async def run_command(*args: str, env: dict[str, str]) -> JsonDict:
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
