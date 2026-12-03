"""QueryConversationHistory user scoping over real SQLite storage."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn
from uuid import UUID

import grpc
import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.conversation import conversation_content_hash
from contextunity.core.tokens import ProjectBound, TokenBuilder

from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore

_GRAPH_RUN_ID = UUID("33333333-3333-4333-8333-333333333333")


class _HandlerContext(grpc.ServicerContext):
    """Records the status code the stream error handler aborts with."""

    def __init__(self) -> None:
        self.code: grpc.StatusCode | None = None

    def is_active(self) -> bool:
        return True

    def time_remaining(self) -> float:
        return 30.0

    def cancel(self) -> bool:
        return False

    def add_callback(self, callback: Callable[[], None]) -> bool:
        _ = callback
        return False

    def peer(self) -> str:
        return "ipv4:127.0.0.1:1"

    def peer_identities(self) -> Sequence[bytes] | None:
        return None

    def peer_identity_key(self) -> str | None:
        return None

    def auth_context(self) -> Mapping[str, bytes]:
        return {}

    def send_initial_metadata(self, initial_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        _ = initial_metadata

    def set_trailing_metadata(self, trailing_metadata: Sequence[tuple[str, str | bytes]]) -> None:
        _ = trailing_metadata

    def abort(self, code: grpc.StatusCode, details: str) -> NoReturn:
        self.code = code
        raise grpc.RpcError(details)

    def abort_with_status(self, status: grpc.Status) -> NoReturn:
        _ = status
        raise grpc.RpcError("aborted")

    def set_code(self, code: grpc.StatusCode) -> None:
        self.code = code

    def set_details(self, details: str) -> None:
        _ = details

    def invocation_metadata(self) -> tuple[tuple[str, str | bytes], ...]:
        return ()


@pytest.fixture(autouse=True)
def clean_auth_context() -> Iterator[None]:
    reset_auth_context()
    yield
    reset_auth_context()


def _authenticate(*permissions: str, user_id: str | None) -> None:
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=permissions,
        ttl_s=60,
        project_binding=ProjectBound("platform"),
        allowed_tenants=("tenant-a",),
        user_id=user_id,
        agent_id="conversation-scope-test",
    )
    set_auth_context(VerifiedAuthContext.from_token(token, "unused"))


async def _query(
    service: BrainService, selector: dict[str, int | str]
) -> tuple[list[str], grpc.StatusCode | None]:
    context = _HandlerContext()
    request = ContextUnit(payload={"tenant_id": "tenant-a", **selector}).to_protobuf(
        contextunit_pb2
    )
    user_ids: list[str] = []
    try:
        async for response in service.QueryConversationHistory(request, context):
            user_ids.append(str(ContextUnit.from_protobuf(response).payload["user_id"]))
    except grpc.RpcError:
        pass
    return user_ids, context.code


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "selector",
    [
        {"projection": "older_than", "older_than_days": 1},
        {"projection": "trace_related", "graph_run_id": str(_GRAPH_RUN_ID)},
    ],
    ids=["older_than", "trace_related"],
)
async def test_tenant_wide_projections_deny_user_bound_tokens(
    tmp_path: Path, selector: dict[str, int | str]
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "scope.sqlite3"), vector_dim=8)
    _ = await store.append_conversation_record(
        record_id=UUID("22222222-2222-4222-8222-222222222222"),
        tenant_id="tenant-a",
        user_id="user-b",
        session_id="session-b",
        role="user",
        kind="message",
        content="user-b secret",
        content_hash=conversation_content_hash("user-b secret"),
        source_hash="sha256:" + "b" * 64,
        graph_run_id=_GRAPH_RUN_ID,
        metadata_version=1,
        idempotency_key="scope:user-b",
        metadata={},
        created_at=datetime(2020, 1, 1, tzinfo=UTC),
    )
    service = BrainService(storage=store)

    _authenticate(Permissions.MEMORY_READ, user_id="user-a")
    denied_rows, denied_code = await _query(service, selector)

    _authenticate(Permissions.MEMORY_READ, user_id=None)
    service_rows, service_code = await _query(service, selector)

    assert (denied_rows, denied_code) == ([], grpc.StatusCode.PERMISSION_DENIED)
    assert (service_rows, service_code) == (["user-b"], None)
