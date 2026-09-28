"""Real Brain RPC tests for SQLite-backed service Engram operation receipts."""

from __future__ import annotations

import asyncio
import sqlite3
import time
from collections.abc import Callable, Generator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import BrainConfig, reset_core_config, set_core_config
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, TokenBuilder, contextunit_pb2, router_pb2_grpc
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.config import get_core_config as get_platform_config
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import (
    CommitEngramConsolidation,
    FinishEngramConsolidation,
    GetEngramOperationReceiptRequest,
    RecordEngramOperationAttemptRequest,
    ServiceEngramDraftV2,
    decode_finalize_engram_consolidation_request,
    encode_finalize_engram_consolidation_request,
)
from contextunity.core.engram_resolution import BrainCellResolutionRef
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import (
    EngramSourceEligibilityRequest,
    GrantEngramSourceInput,
    SelectEngramSourcesReceipt,
    SelectEngramSourcesRequest,
    SetTenantEngramAuthorityInput,
)
from contextunity.core.engrams import EngramKind
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.parsing import json_dumps, json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.search_cells import SearchScope, terminal_project_scope_path
from contextunity.core.signing import HmacBackend
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.consolidation.models import EngramConsolidationRequest
from contextunity.router.cortex.consolidation.runner import EngramConsolidationRunner
from contextunity.router.cortex.consolidation.service import EngramConsolidationService
from contextunity.router.modules.models.types import ModelRequest
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RouterPermissionInterceptor

from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    TENANT_ID,
    brain_client,
    brain_server,
    brain_service,
    create_edge,
    source_cell,
)
from tests.integration.brain.engram_test_support import (
    engram_config as make_engram_config,
)

pytest_plugins = ("tests.integration_inproc.router_registration_push_support",)
pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_PROJECT_ID = "platform"
_INPUT_DIGEST = "a" * 64


@pytest.fixture
def engram_config() -> Generator[BrainConfig, None, None]:
    config = make_engram_config()
    set_core_config(config)
    try:
        yield config
    finally:
        reset_core_config()


def _service_token(
    audience: ProjectEngramAudience | TenantEngramAudience,
    *,
    producer_project_id: str = _PROJECT_ID,
) -> ContextToken:
    now = time.time()
    binding = EngramServiceBinding(
        issuer="contextunity.router",
        service_id="contextunity.router",
        purpose="engram_consolidation",
        tenant_id=audience.tenant_id,
        producer_project_id=producer_project_id,
        audience=audience,
    )
    return ContextToken(
        token_id=str(uuid4()),
        project_binding=ProjectBound(producer_project_id),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=(audience.tenant_id,),
        exp_unix=now + 240,
        iat=now,
        service_binding=binding,
    )


def _service_client(
    host: str,
    audience: ProjectEngramAudience | TenantEngramAudience,
    *,
    producer_project_id: str = _PROJECT_ID,
) -> BrainClient:
    return BrainClient(
        host=host,
        token=_service_token(audience, producer_project_id=producer_project_id),
        tenant_id=audience.tenant_id,
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


def _selection_request(
    audience: ProjectEngramAudience | TenantEngramAudience,
    *,
    max_source_refs: int = 8,
) -> SelectEngramSourcesRequest:
    now = datetime.now(UTC)
    return SelectEngramSourcesRequest(
        audience=audience,
        accepted_at_start=now - timedelta(days=1),
        accepted_at_end=now + timedelta(days=1),
        max_source_refs=max_source_refs,
    )


async def _grant_source(
    client: BrainClient,
    *,
    source_id: UUID,
    revision_id: UUID,
    audience: ProjectEngramAudience | TenantEngramAudience,
    expected_revision: int = 0,
) -> None:
    await client.grant_engram_source(
        GrantEngramSourceInput(
            tenant_id=audience.tenant_id,
            audience_kind=audience.kind,
            audience_id=audience.project_id if audience.kind == "project" else audience.tenant_id,
            source_kind="cell_source",
            source_id=str(source_id),
            source_revision_id=str(revision_id),
            expected_revision=expected_revision,
        )
    )


def _attempt(
    *,
    operation_id: UUID,
    audience: ProjectEngramAudience | TenantEngramAudience,
    selection: SelectEngramSourcesReceipt,
    input_digest: str = _INPUT_DIGEST,
) -> RecordEngramOperationAttemptRequest:
    return RecordEngramOperationAttemptRequest(
        operation_id=operation_id,
        audience=audience,
        input_digest_version=2,
        input_digest=input_digest,
        selection=selection,
        previous_engram_id=None,
        expected_revision=None,
    )


@pytest.mark.asyncio
async def test_tenant_receipt_no_change_replay_stale_age_and_not_found(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    db_path = tmp_path / "tenant-operation.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    source = await source_cell(store, user_id=None, visibility="tenant", scope_path="tenant_a.shared")
    audience = TenantEngramAudience(kind="tenant", tenant_id=TENANT_ID)
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await admin.set_tenant_engram_authority(
                SetTenantEngramAuthorityInput(
                    tenant_id=TENANT_ID,
                    publisher_project_id=_PROJECT_ID,
                    expected_revision=0,
                )
            )
            async with _service_client(host, audience) as eligibility_client:
                eligibility = await eligibility_client.check_engram_source_eligibility(
                    EngramSourceEligibilityRequest(audience=audience)
                )
                assert eligibility.eligible is False
            await _grant_source(
                admin,
                source_id=source.source_id,
                revision_id=source.revision_id,
                audience=audience,
            )

        async with _service_client(host, audience) as client:
            eligibility = await client.check_engram_source_eligibility(
                EngramSourceEligibilityRequest(audience=audience)
            )
            assert eligibility.eligible is True
            selection = await client.select_engram_sources(_selection_request(audience))
            assert len(selection.cells) == 1
            assert selection.edges == ()
            operation_id = uuid4()
            attempt = _attempt(operation_id=operation_id, audience=audience, selection=selection)
            reserved = await client.record_engram_operation_attempt(attempt)
            replayed = await client.record_engram_operation_attempt(attempt)
            assert reserved == replayed
            assert reserved.status == "running"
            assert reserved.actor_audit.kind == "service"

            finish = FinishEngramConsolidation(
                action="finish",
                operation_id=operation_id,
                audience=audience,
                input_digest_version=2,
                input_digest=_INPUT_DIGEST,
                selection=selection,
                status="no_change",
                failure_code="no_change",
            )
            finished = await client.finalize_engram_consolidation(finish)
            assert finished.status == "no_change"
            assert await client.finalize_engram_consolidation(finish) == finished
            assert (
                await client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=operation_id, audience=audience)
                )
                == finished
            )

            with pytest.raises(PlatformServiceError):
                await client.record_engram_operation_attempt(
                    _attempt(
                        operation_id=operation_id,
                        audience=audience,
                        selection=selection,
                        input_digest="b" * 64,
                    )
                )

            stale_id = uuid4()
            await client.record_engram_operation_attempt(
                _attempt(operation_id=stale_id, audience=audience, selection=selection)
            )
            with sqlite3.connect(str(db_path)) as db:
                db.execute(
                    "UPDATE engram_operations SET last_attempt_at=? WHERE tenant_id=? AND owner_kind='tenant' AND owner_id=? AND operation_id=?",
                    (
                        (datetime.now(UTC) - timedelta(seconds=301)).isoformat(timespec="microseconds"),
                        TENANT_ID,
                        TENANT_ID,
                        str(stale_id),
                    ),
                )
            stale = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=stale_id, audience=audience)
            )
            assert stale.status == "interrupted"

            missing_id = uuid4()
            with pytest.raises(PlatformServiceError) as missing:
                await client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=missing_id, audience=audience)
                )
            assert missing.value.details.get("upstream_error_code") == "BRAIN_ENGRAM_OPERATION_NOT_FOUND"

        async with brain_client(host, Permissions.BRAIN_READ) as user_client:
            with pytest.raises(PlatformServiceError):
                await user_client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=operation_id, audience=audience)
                )
            with pytest.raises(PlatformServiceError):
                await user_client.check_engram_source_eligibility(EngramSourceEligibilityRequest(audience=audience))

    with sqlite3.connect(str(db_path)) as db:
        count = db.execute("SELECT count(*) FROM engrams WHERE owner_kind='tenant'").fetchone()[0]
    assert count == 0


@pytest.mark.asyncio
async def test_project_commit_is_atomic_replayable_and_persists_exact_scope_after_restart(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    db_path = tmp_path / "project-commit.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    scope_path = terminal_project_scope_path(tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    source = await source_cell(store, user_id=None, visibility="tenant", scope_path=scope_path)
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    operation_id = uuid4()
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await _grant_source(
                admin,
                source_id=source.source_id,
                revision_id=source.revision_id,
                audience=audience,
            )
        async with _service_client(host, audience) as client:
            selection = await client.select_engram_sources(_selection_request(audience))
            attempt = _attempt(operation_id=operation_id, audience=audience, selection=selection)
            await client.record_engram_operation_attempt(attempt)
            draft = ServiceEngramDraftV2(
                markdown="# Project runbook",
                kind=EngramKind.RUNBOOK,
                linked_cell_ids=(source.cell_id,),
                evidence_refs=(BrainCellResolutionRef(id=source.cell_id),),
                submitted_confidence=0.8,
            )
            commit = CommitEngramConsolidation(
                action="commit",
                operation_id=operation_id,
                audience=audience,
                input_digest_version=2,
                input_digest=_INPUT_DIGEST,
                selection=selection,
                previous_engram_id=None,
                expected_revision=None,
                draft=draft,
            )
            round_tripped = ContextUnit.from_protobuf(
                ContextUnit(payload=encode_finalize_engram_consolidation_request(commit)).to_protobuf(contextunit_pb2)
            )
            decode_finalize_engram_consolidation_request(round_tripped.payload)
            result = await client.finalize_engram_consolidation(commit)
            replayed = await client.finalize_engram_consolidation(commit)
            assert replayed == result
            assert result.status == "committed"
            assert result.engram_id is not None
            assert result.outcome_revision == 1

            token = _service_token(audience)
            auth = VerifiedAuthContext.from_token(
                token,
                "service-engram-commit-test",
                project_binding=ProjectBound(_PROJECT_ID),
                active_tenant=TENANT_ID,
            )
            subject = EngramVerifiedSubject.from_auth_context(auth, tenant_id=TENANT_ID)
            record = await store.get_owned_engram(
                subject=subject,
                owner=EngramOwner.from_audience(audience, producer_project_id=_PROJECT_ID),
                engram_id=str(result.engram_id),
            )
            assert record is not None
            assert record.provenance.scope == SearchScope(mode="exact", path=scope_path)

    restarted_store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    async with brain_server(brain_service(restarted_store), engram_config) as host:
        async with _service_client(host, audience) as client:
            persisted = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=operation_id, audience=audience)
            )
    assert persisted == result
    with sqlite3.connect(str(db_path)) as db:
        row = db.execute(
            "SELECT count(*) FROM engrams WHERE tenant_id=? AND owner_kind='project' AND owner_id=?",
            (TENANT_ID, _PROJECT_ID),
        ).fetchone()
    assert row is not None and row[0] == 1


@pytest.mark.asyncio
async def test_project_commit_rejects_source_visibility_change_without_canonical_write(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    store = SqliteBrainStore(db_path=str(tmp_path / "stale-source.sqlite3"), vector_dim=8)
    source = await source_cell(store, user_id=None, visibility="tenant", scope_path="tenant_a.shared")
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    operation_id = uuid4()
    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await _grant_source(
                admin,
                source_id=source.source_id,
                revision_id=source.revision_id,
                audience=audience,
            )
        async with _service_client(host, audience) as client:
            selection = await client.select_engram_sources(_selection_request(audience))
            await client.record_engram_operation_attempt(
                _attempt(operation_id=operation_id, audience=audience, selection=selection)
            )
            with sqlite3.connect(str(tmp_path / "stale-source.sqlite3")) as db:
                db.execute(
                    "UPDATE cell_sources SET visibility='user' WHERE tenant_id=? AND source_id=?",
                    (TENANT_ID, str(source.source_id)),
                )
            commit = CommitEngramConsolidation(
                action="commit",
                operation_id=operation_id,
                audience=audience,
                input_digest_version=2,
                input_digest=_INPUT_DIGEST,
                selection=selection,
                previous_engram_id=None,
                expected_revision=None,
                draft=ServiceEngramDraftV2(
                    markdown="# Must not commit",
                    kind=EngramKind.RUNBOOK,
                    linked_cell_ids=(source.cell_id,),
                    evidence_refs=(BrainCellResolutionRef(id=source.cell_id),),
                    submitted_confidence=0.8,
                ),
            )
            with pytest.raises(PlatformServiceError):
                await client.finalize_engram_consolidation(commit)

    with sqlite3.connect(str(tmp_path / "stale-source.sqlite3")) as db:
        count = db.execute("SELECT count(*) FROM engrams WHERE owner_kind='project'").fetchone()[0]
        status = db.execute(
            "SELECT status FROM engram_operations WHERE operation_id=?", (str(operation_id),)
        ).fetchone()[0]
    assert count == 0
    assert status == "running"


@pytest.mark.asyncio
async def test_production_runner_uses_generated_brain_client_for_commit(
    tmp_path: Path, engram_config: BrainConfig, router_permission_config: RouterConfig
) -> None:
    """The Router runner crosses its real Brain SDK client into Brain gRPC and SQLite."""
    store = SqliteBrainStore(db_path=str(tmp_path / "runner-client.sqlite3"), vector_dim=8)
    source = await source_cell(
        store,
        user_id=None,
        visibility="tenant",
        scope_path=terminal_project_scope_path(tenant_id=TENANT_ID, project_id=_PROJECT_ID),
    )
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    config = router_permission_config
    config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
        update={"enabled": True, "window_seconds": 604_800}
    )

    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await _grant_source(
                admin,
                source_id=source.source_id,
                revision_id=source.revision_id,
                audience=audience,
            )

        operation_id = uuid4()
        generation_calls: list[bool] = []

        async def generate(_: RouterConfig, __: ModelRequest) -> str:
            generation_calls.append(True)
            return (
                '{"markdown":"A current project fact","kind":"runbook",'
                '"linked_cell_aliases":["c1"],"evidence_aliases":["c1"],'
                '"submitted_confidence":0.8}'
            )

        service = EngramConsolidationService(
            lambda: config,
            brain_client_factory=lambda _config, bound_audience, producer_project_id: _service_client(
                host, bound_audience, producer_project_id=producer_project_id
            ),
            generate=generate,
        )
        result = await EngramConsolidationRunner(service).run(
            EngramConsolidationRequest(operation_id=operation_id, audience=audience),
            initiator_user_id=None,
            producer_project_id=_PROJECT_ID,
        )
        assert result.status == "committed"
        assert result.engram_id is not None
        assert len(generation_calls) == 1

        async with _service_client(host, audience) as client:
            persisted = await client.get_engram_operation_receipt(
                GetEngramOperationReceiptRequest(operation_id=operation_id, audience=audience)
            )
    assert persisted == result


@pytest.mark.asyncio
async def test_registered_timer_uses_model_gateway_and_commits_brain_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    engram_config: BrainConfig,
    registration_router_config: RouterConfig,
    registration_signing_backend: Callable[[str], None],
) -> None:
    """A registered timer tick uses the real local-model adapter and Brain RPC."""
    from tests.integration_inproc.router_registration_push_support import RegistrationClient

    db_path = tmp_path / "scheduled-gateway.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    source = await source_cell(
        store,
        user_id=None,
        visibility="tenant",
        scope_path=terminal_project_scope_path(tenant_id=TENANT_ID, project_id=_PROJECT_ID),
    )
    provider_requests: list[bytes] = []
    draft = {
        "markdown": "A current project fact",
        "kind": "runbook",
        "linked_cell_aliases": ["c1"],
        "evidence_aliases": ["c1"],
        "submitted_confidence": 0.8,
    }
    response_body = json_dumps(
        {
            "id": "chatcmpl-scheduled",
            "object": "chat.completion",
            "created": 0,
            "model": "scheduled-engram",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": json_dumps(draft)},
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 20, "total_tokens": 30},
        }
    ).encode()

    async def serve_model(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            headers = await reader.readuntil(b"\r\n\r\n")
            content_length = next(
                int(line.partition(b":")[2].strip())
                for line in headers.split(b"\r\n")
                if line.lower().startswith(b"content-length:")
            )
            provider_requests.append(headers + await reader.readexactly(content_length))
            writer.write(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: "
                + str(len(response_body)).encode()
                + b"\r\nConnection: close\r\n\r\n"
                + response_body
            )
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    model_server = await asyncio.start_server(serve_model, "127.0.0.1", 0)
    try:
        assert model_server.sockets
        model_port = model_server.sockets[0].getsockname()[1]
        config = registration_router_config
        config.local.ollama_base_url = f"http://127.0.0.1:{model_port}/v1"
        config.models.default_llm = "local/scheduled-engram"
        config.memory.engram_consolidation = config.memory.engram_consolidation.model_copy(
            update={
                "enabled": True,
                "window_seconds": 604_800,
                "max_targets_per_tick": 2,
            }
        )
        registration_signing_backend(_PROJECT_ID)
        async with brain_server(brain_service(store), engram_config) as host:
            async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
                await _grant_source(
                    admin,
                    source_id=source.source_id,
                    revision_id=source.revision_id,
                    audience=audience,
                )

            service = EngramConsolidationService(
                lambda: config,
                brain_client_factory=lambda _config, bound_audience, producer_project_id: _service_client(
                    host, bound_audience, producer_project_id=producer_project_id
                ),
            )
            dispatcher = DispatcherService(engram_consolidation=service)
            router_server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
            router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, router_server)
            router_port = router_server.add_insecure_port("127.0.0.1:0")
            await router_server.start()
            try:
                registration = RegistrationClient(f"127.0.0.1:{router_port}", TokenBuilder())
                platform_security = get_platform_config().security
                original_secret = platform_security.platform_secret
                try:
                    monkeypatch.setattr(platform_security, "platform_secret", config.security.platform_secret)
                    response = await registration.register(
                        {
                            "project_id": _PROJECT_ID,
                            "allowed_tenants": [TENANT_ID],
                            "default_graph": "scheduled-engram-test",
                            "graph": {
                                "scheduled-engram-test": {
                                    "builtin": "dispatcher",
                                    "router_callbacks": ["allowed_node"],
                                }
                            },
                            "policy": {},
                        }
                    )
                    assert response.get("status") == "ok"
                finally:
                    monkeypatch.setattr(platform_security, "platform_secret", original_secret)
                    await registration.close()

                assert any(target.audience == audience for target in dispatcher.active_engram_scopes())
                await dispatcher.consolidation_timer().run_once()
            finally:
                await router_server.stop(5.0)

            with sqlite3.connect(str(db_path)) as db:
                rows = db.execute(
                    "SELECT operation_id FROM engram_operations "
                    "WHERE tenant_id=? AND owner_kind='project' AND owner_id=?",
                    (TENANT_ID, _PROJECT_ID),
                ).fetchall()
            assert len(rows) == 1
            operation_id = UUID(rows[0][0])
            async with _service_client(host, audience) as client:
                receipt = await client.get_engram_operation_receipt(
                    GetEngramOperationReceiptRequest(operation_id=operation_id, audience=audience)
                )
            assert receipt.status == "committed"
            assert receipt.engram_id is not None
            token = _service_token(audience)
            auth = VerifiedAuthContext.from_token(
                token,
                "scheduled-engram-readback",
                project_binding=ProjectBound(_PROJECT_ID),
                active_tenant=TENANT_ID,
            )
            engram = await store.get_owned_engram(
                subject=EngramVerifiedSubject.from_auth_context(auth, tenant_id=TENANT_ID),
                owner=EngramOwner.from_audience(audience, producer_project_id=_PROJECT_ID),
                engram_id=str(receipt.engram_id),
            )
            assert engram is not None
            assert engram.markdown == draft["markdown"]

        assert len(provider_requests) == 1
        request_head, request_body = provider_requests[0].split(b"\r\n\r\n", 1)
        assert request_head.startswith(b"POST /v1/chat/completions HTTP/1.1")
        provider_payload = as_json_dict(json_loads(request_body))
        assert provider_payload["model"] == "scheduled-engram"
        assert provider_payload["response_format"] == {"type": "json_object"}
        messages = as_json_dict_list(provider_payload["messages"])
        selected_prompt = next(message["content"] for message in messages if message.get("role") == "user")
        assert isinstance(selected_prompt, str)
        assert "operator-approved source material" in selected_prompt
        assert '"alias":"c1"' in selected_prompt
    finally:
        model_server.close()
        await model_server.wait_closed()


@pytest.mark.asyncio
async def test_tenant_selection_caps_total_refs_and_filters_then_reactivates_stale_grants(
    tmp_path: Path, engram_config: BrainConfig
) -> None:
    """Selection honors the total source budget and the current authority revision."""
    store = SqliteBrainStore(db_path=str(tmp_path / "selection-bound.sqlite3"), vector_dim=8)
    sources = tuple(
        [await source_cell(store, user_id=None, visibility="tenant", scope_path="tenant_a.shared") for _ in range(3)]
    )
    edges = (
        await create_edge(
            store,
            tenant_id=TENANT_ID,
            source_cell_id=sources[0].cell_id,
            target_cell_id=sources[1].cell_id,
        ),
        await create_edge(
            store,
            tenant_id=TENANT_ID,
            source_cell_id=sources[1].cell_id,
            target_cell_id=sources[2].cell_id,
        ),
    )
    audience = TenantEngramAudience(kind="tenant", tenant_id=TENANT_ID)

    async with brain_server(brain_service(store), engram_config) as host:
        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await admin.set_tenant_engram_authority(
                SetTenantEngramAuthorityInput(
                    tenant_id=TENANT_ID,
                    publisher_project_id=_PROJECT_ID,
                    expected_revision=0,
                )
            )
            for source in sources:
                await _grant_source(
                    admin,
                    source_id=source.source_id,
                    revision_id=source.revision_id,
                    audience=audience,
                )
            for edge in edges:
                await admin.grant_engram_source(
                    GrantEngramSourceInput(
                        tenant_id=TENANT_ID,
                        audience_kind="tenant",
                        audience_id=TENANT_ID,
                        source_kind="cell_edge_revision",
                        source_id=str(edge.edge_id),
                        source_revision_id=str(edge.revision_id),
                        expected_revision=0,
                    )
                )

        async with _service_client(host, audience) as client:
            request = _selection_request(audience, max_source_refs=4)
            first = await client.select_engram_sources(request)
            assert len(first.cells) == 3
            assert len(first.edges) == 1
            assert len(first.cells) + len(first.edges) <= request.max_source_refs

            same_second_cell = first.cells[0]
            cell_boundary = await client.select_engram_sources(
                SelectEngramSourcesRequest(
                    audience=audience,
                    accepted_at_start=same_second_cell.accepted_at - timedelta(seconds=1),
                    accepted_at_end=same_second_cell.accepted_at + timedelta(milliseconds=500),
                    max_source_refs=4,
                )
            )
            assert same_second_cell.cell_id in {cell.cell_id for cell in cell_boundary.cells}

            same_second_edge = first.edges[0]
            edge_boundary = await client.select_engram_sources(
                SelectEngramSourcesRequest(
                    audience=audience,
                    accepted_at_start=min(cell.accepted_at for cell in first.cells) - timedelta(days=1),
                    accepted_at_end=same_second_edge.created_at + timedelta(milliseconds=500),
                    max_source_refs=4,
                )
            )
            assert same_second_edge.edge_id in {edge.edge_id for edge in edge_boundary.edges}

        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            await admin.set_tenant_engram_authority(
                SetTenantEngramAuthorityInput(
                    tenant_id=TENANT_ID,
                    publisher_project_id=_PROJECT_ID,
                    expected_revision=1,
                )
            )

        async with _service_client(host, audience) as client:
            stale = await client.select_engram_sources(_selection_request(audience, max_source_refs=4))
            assert stale.tenant_authority_revision == 2
            assert stale.cells == ()
            assert stale.edges == ()

        async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
            for source in sources:
                await _grant_source(
                    admin,
                    source_id=source.source_id,
                    revision_id=source.revision_id,
                    audience=audience,
                    expected_revision=1,
                )
            for edge in edges:
                await admin.grant_engram_source(
                    GrantEngramSourceInput(
                        tenant_id=TENANT_ID,
                        audience_kind="tenant",
                        audience_id=TENANT_ID,
                        source_kind="cell_edge_revision",
                        source_id=str(edge.edge_id),
                        source_revision_id=str(edge.revision_id),
                        expected_revision=1,
                    )
                )

        async with _service_client(host, audience) as client:
            refreshed = await client.select_engram_sources(_selection_request(audience, max_source_refs=4))
            assert refreshed.tenant_authority_revision == 2
            assert len(refreshed.cells) == 3
            assert len(refreshed.edges) == 1
            assert len(refreshed.cells) + len(refreshed.edges) <= 4
