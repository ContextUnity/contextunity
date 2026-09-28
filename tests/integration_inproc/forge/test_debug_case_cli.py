"""Forge DebugCase CLI exercises the bounded Brain gRPC contract."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import brain_pb2_grpc
from contextunity.core.config import get_core_config, reset_core_config
from contextunity.core.narrowing import as_json_dict
from contextunity.core.sdk import BrainClient
from contextunity.core.signing import (
    HmacBackend,
    get_signing_backend,
    reset_signing_backend,
    set_signing_backend,
)
from contextunity.core.token_utils import serialize_token
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonValue
from contextunity.core.udb import (
    DebugCase,
    DebugCaseDetail,
    DebugCaseQuery,
    FaultOccurrence,
    UdbComparisonKey,
)
from contextunity.forge.cli.app import app
from contextunity.forge.data.brain_admin_client import BrainAdminClient
from pydantic import TypeAdapter
from typer.testing import CliRunner

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_TENANT_ID = "acme"
_EMPTY_CONTEXT: dict[str, JsonValue] = {}


@pytest.fixture(autouse=True)
def inproc_auth_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Configure the production Brain interceptor for an isolated local server."""
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.core.config import reset_core_config as reset_brain_config
    from contextunity.core.authz.context import reset_auth_context
    from contextunity.core.config.models import RedisConfig, SharedSecurityConfig
    from contextunity.core.sdk.identity import reset_project_identity, set_project_identity

    reset_auth_context()
    reset_core_config()
    reset_brain_config()
    monkeypatch.setenv("CU_PLATFORM_SECRET", "test-secret-1234")
    monkeypatch.setenv("CU_PROJECT_SECRET", "")
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "local_mode", True)
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")
    brain_config = get_brain_config()
    monkeypatch.setattr(brain_config, "local_mode", True)
    monkeypatch.setattr(brain_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(
        brain_config,
        "security",
        SharedSecurityConfig(platform_secret="test-secret-1234"),
    )
    set_project_identity(project_id="test-project", allowed_tenants=("test-project",))
    set_signing_backend(HmacBackend("test-project", "test-secret-1234"))
    try:
        yield
    finally:
        reset_auth_context()
        reset_signing_backend()
        reset_project_identity()
        reset_core_config()
        reset_brain_config()


@pytest.fixture
async def brain_grpc_addr(inproc_auth_env: None, tmp_path: Path) -> AsyncIterator[str]:
    """Run the real Brain servicer and authorization interceptor over grpc.aio."""
    from contextunity.brain.core.config import get_core_config as get_brain_config
    from contextunity.brain.service.brain_service import BrainService
    from contextunity.brain.service.interceptors import BrainPermissionInterceptor
    from contextunity.brain.storage.sqlite import SqliteBrainStore

    config = get_brain_config()
    config.embeddings.provider = "deterministic"
    config.embeddings.dimension = 8
    store = SqliteBrainStore(db_path=str(tmp_path / "brain.sqlite3"), vector_dim=8)
    server = grpc.aio.server(interceptors=[BrainPermissionInterceptor(shield_url="", config=config)])
    brain_pb2_grpc.add_BrainServiceServicer_to_server(BrainService(store), server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


def _operator_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx=_EMPTY_CONTEXT,
        permissions=("admin:read", "trace:read", "trace:write"),
        allowed_tenants=(_TENANT_ID,),
        ttl_s=3600.0,
    )


def _occurrence(*, fingerprint: str, trace_id: UUID) -> FaultOccurrence:
    return FaultOccurrence(
        occurrence_id=uuid4(),
        tenant_id=_TENANT_ID,
        producer_id="forge:debug-case-cli",
        idempotency_key=f"forge-debug-case:{uuid4()}",
        fingerprint_version="contextunity.udb-fingerprint/v1",
        fingerprint=fingerprint,
        fault_class="upstream_fault",
        operation_kind="brain_search",
        fault_code="brain.search.unavailable",
        comparison_key=UdbComparisonKey(
            tenant_id=_TENANT_ID,
            operation_kind="brain_search",
            capability_class="brain:search",
        ),
        trace_id=trace_id,
        occurred_at=datetime(2026, 7, 20, 10, 0, tzinfo=UTC),
    )


@pytest.mark.asyncio
async def test_debug_cases_and_detail_use_bounded_real_brain_reads(
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI JSON retains tenant scope and both server-enforced read limits."""
    from contextunity.brain.core.config import get_core_config as get_brain_config

    monkeypatch.setattr(get_brain_config().udb, "enabled", True)
    token = _operator_token(TokenBuilder())
    trace_id = uuid4()
    async with BrainClient(host=brain_grpc_addr, token=token) as writer:
        case = await writer.report_fault_occurrence(_occurrence(fingerprint="a" * 64, trace_id=trace_id))
        case = await writer.report_fault_occurrence(_occurrence(fingerprint="a" * 64, trace_id=trace_id))
        other_case = await writer.report_fault_occurrence(_occurrence(fingerprint="b" * 64, trace_id=trace_id))

    signing_backend = get_signing_backend()
    assert isinstance(signing_backend, HmacBackend)
    monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", serialize_token(token, backend=signing_backend))
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)

    async with BrainAdminClient() as client:
        cases = await client.query_debug_cases(
            tenant_id=_TENANT_ID,
            query=DebugCaseQuery(trace_id=trace_id, limit=1),
        )
        detail = await client.get_debug_case_detail(
            tenant_id=_TENANT_ID,
            case_id=str(case.case_id),
            history_limit=1,
        )

    assert len(cases) == 1
    assert isinstance(cases[0], DebugCase)
    assert cases[0].tenant_id == _TENANT_ID
    assert isinstance(detail, DebugCaseDetail)
    assert detail.case.case_id == case.case_id
    assert len(detail.occurrences) == 1

    runner = CliRunner()
    listed = await asyncio.to_thread(
        runner.invoke,
        app,
        [
            "debug-cases",
            "--tenant",
            _TENANT_ID,
            "--trace-id",
            str(trace_id),
            "--limit",
            "1",
            "--json",
        ],
    )
    assert listed.exit_code == 0, listed.stdout
    listed_cases = TypeAdapter(list[DebugCase]).validate_python(as_json_dict(json.loads(listed.stdout))["cases"])
    assert len(listed_cases) == 1
    assert listed_cases[0].case_id in {case.case_id, other_case.case_id}
    assert listed_cases[0].tenant_id == _TENANT_ID

    recurring = await asyncio.to_thread(
        runner.invoke,
        app,
        [
            "debug-cases",
            "--tenant",
            _TENANT_ID,
            "--trace-id",
            str(trace_id),
            "--recurring",
            "--limit",
            "2",
            "--json",
        ],
    )
    assert recurring.exit_code == 0, recurring.stdout
    recurring_cases = TypeAdapter(list[DebugCase]).validate_python(as_json_dict(json.loads(recurring.stdout))["cases"])
    assert [item.case_id for item in recurring_cases] == [case.case_id]
    assert recurring_cases[0].fault_count == 2

    detailed = await asyncio.to_thread(
        runner.invoke,
        app,
        [
            "debug-case",
            str(case.case_id),
            "--tenant",
            _TENANT_ID,
            "--history-limit",
            "1",
            "--json",
        ],
    )
    assert detailed.exit_code == 0, detailed.stdout
    detailed_payload = DebugCaseDetail.model_validate(as_json_dict(json.loads(detailed.stdout)))
    assert detailed_payload.case.case_id == case.case_id
    assert detailed_payload.case.tenant_id == _TENANT_ID
    assert len(detailed_payload.occurrences) == 1
    assert detailed_payload.occurrences[0].trace_id == trace_id

    denied = await asyncio.to_thread(
        runner.invoke,
        app,
        [
            "debug-cases",
            "--tenant",
            "other-tenant",
            "--json",
        ],
    )
    assert denied.exit_code != 0
    assert denied.exception is not None
    assert "PERMISSION_DENIED" in str(denied.exception)
    assert str(case.case_id) not in denied.stdout
    assert str(other_case.case_id) not in denied.stdout
