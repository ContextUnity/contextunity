"""Brain service-consolidation authorization over verified service-token claims."""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import grpc
import pytest
from contextunity.core import ContextToken, ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.engram_audience import ProjectEngramAudience
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import SelectEngramSourcesRequest
from contextunity.core.tokens import ProjectBound, TokenKind

from contextunity.brain.service.brain_service import BrainService
from contextunity.brain.storage.sqlite import SqliteBrainStore

_AUDIENCE = ProjectEngramAudience(kind="project", tenant_id="tenant-a", project_id="project-a")


@pytest.fixture(autouse=True)
def clean_auth_context() -> Iterator[None]:
    reset_auth_context()
    yield
    reset_auth_context()


def _service_token() -> ContextToken:
    now = time.time()
    return ContextToken(
        token_id=str(uuid4()),
        token_kind=TokenKind.SERVICE,
        project_binding=ProjectBound("project-a"),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=("tenant-a",),
        iat=now,
        exp_unix=now + 60,
        service_binding=EngramServiceBinding(
            issuer="contextunity.router",
            service_id="contextunity.router",
            purpose="engram_consolidation",
            tenant_id="tenant-a",
            producer_project_id="project-a",
            audience=_AUDIENCE,
        ),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("claim", "value"),
    [
        (None, None),
        ("token_kind", TokenKind.ROOT),
        ("token_kind", TokenKind.SESSION),
        ("token_id", str(uuid4()).upper()),
        ("token_id", "router-brain-service"),
    ],
    ids=["service", "root-kind", "session-kind", "uppercase-id", "named-id"],
)
async def test_source_selection_requires_uuid4_service_claims(
    tmp_path: Path, claim: str | None, value: str | None
) -> None:
    token = _service_token()
    set_auth_context(
        VerifiedAuthContext.from_token(token, "verified-token", active_tenant="tenant-a")
    )
    if claim is not None:
        # Construction rejects these claims; tamper afterwards to reach the handler's own check.
        object.__setattr__(token, claim, value)
    codes: list[grpc.StatusCode] = []

    async def abort(code: grpc.StatusCode, _details: str) -> None:
        codes.append(code)
        raise grpc.RpcError()

    context = MagicMock(spec=grpc.ServicerContext)
    context.abort = abort
    now = datetime.now(UTC)
    selection = SelectEngramSourcesRequest(
        audience=_AUDIENCE,
        accepted_at_start=now - timedelta(days=1),
        accepted_at_end=now,
        max_source_refs=1,
    )
    request = ContextUnit(payload=selection.model_dump(mode="json")).to_protobuf(contextunit_pb2)
    service = BrainService(
        storage=SqliteBrainStore(db_path=str(tmp_path / "binding.sqlite3"), vector_dim=8)
    )

    if claim is None:
        response = await service.SelectEngramSources(request, context)
        assert ContextUnit.from_protobuf(response).payload
        assert codes == []
        return
    with pytest.raises(grpc.RpcError):
        _ = await service.SelectEngramSources(request, context)
    assert codes == [grpc.StatusCode.INVALID_ARGUMENT]


pytestmark = [pytest.mark.integration, pytest.mark.inproc]
