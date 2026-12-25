"""Shared identity and Forge readback for Router runtime-evidence trace tests."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.payload import get_str
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict, is_json_dict, is_object_list
from contextunity.forge.data.brain_admin_client import BrainAdminClient

TENANT_ID = "test-project"


def runtime_token(builder: TokenBuilder) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=(Permissions.TRACE_WRITE, Permissions.ADMIN_ALL),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        ttl_s=3600.0,
        agent_id="runtime-evidence-roundtrip",
    )


def set_forge_bearer(monkeypatch: pytest.MonkeyPatch, token: ContextToken) -> None:
    """Let ``BrainAdminClient`` authenticate as the admin reader ``token``."""
    monkeypatch.setenv(
        "CU_FORGE_BOOTSTRAP_BEARER",
        serialize_token(token, backend=HmacBackend(TENANT_ID, "test-secret-1234")),
    )


async def search_trace_rows(client: BrainAdminClient, *, limit: int) -> list[JsonDict]:
    """Return the tenant's trace summaries from Forge's admin search."""
    search_result = await client.admin_search_traces(tenant_id=TENANT_ID, hours=None, limit=limit)
    traces = search_result.get("traces")
    if not is_object_list(traces):
        pytest.fail("Forge admin_search_traces did not return a traces list")
    return [trace for trace in traces if is_json_dict(trace)]


def rows_with_id(rows: list[JsonDict], trace_id: str) -> list[JsonDict]:
    return [row for row in rows if get_str(row, "id") == trace_id]


async def trace_detail(client: BrainAdminClient, trace_id: str) -> JsonDict:
    detail = await client.admin_get_trace_details(trace_id)
    if not is_json_dict(detail):
        pytest.fail("Forge admin_get_trace_details did not return a JSON object")
    return detail
