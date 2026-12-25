"""Opt-in scheduled Engram consolidation with a real model and synthetic Brain data."""

from __future__ import annotations

import os
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.brain.core.config import reset_core_config, set_core_config
from contextunity.brain.engrams.edge_evidence_receipts import EngramVerifiedSubject
from contextunity.brain.engrams.owner import EngramOwner
from contextunity.brain.storage.sqlite import SqliteBrainStore
from contextunity.core import ContextToken, TokenBuilder, router_pb2_grpc
from contextunity.core.authz.context import VerifiedAuthContext
from contextunity.core.config import get_core_config as get_platform_config
from contextunity.core.engram_audience import ProjectEngramAudience, TenantEngramAudience
from contextunity.core.engram_operations import GetEngramOperationReceiptRequest
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.engram_sources import GrantEngramSourceInput, SelectEngramSourcesRequest
from contextunity.core.logging import ContextUnitFormatter
from contextunity.core.narrowing import as_json_dict
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk.clients.brain import BrainClient
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.signing import HmacBackend
from contextunity.router.core.config import load_config
from contextunity.router.core.registry import graph_registry
from contextunity.router.cortex.consolidation.service import EngramConsolidationService
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.router.service.server import (
    drain_consolidation_task,
    start_consolidation_timer_if_enabled,
)

from services.brain.tests.engram_evidence_test_support import TENANT_ID, source_cell
from tests.integration.brain.engram_test_support import (
    PLATFORM_SECRET,
    brain_client,
    brain_server,
    brain_service,
    engram_config,
)
from tests.integration_inproc.router_registration_push_support import RegistrationClient

pytest_plugins = ("tests.integration_inproc.router_registration_push_support",)
pytestmark = [pytest.mark.integration, pytest.mark.integration_live, pytest.mark.slow]

_PROJECT_ID = "platform"
_SYNTHETIC_SOURCE_TEXT = "operator-approved source material"


def _service_token(audience: ProjectEngramAudience | TenantEngramAudience) -> ContextToken:
    now = time.time()
    return ContextToken(
        token_id=str(uuid4()),
        project_binding=ProjectBound(_PROJECT_ID),
        permissions=("brain:engram:consolidate",),
        allowed_tenants=(audience.tenant_id,),
        exp_unix=now + 240,
        iat=now,
        service_binding=EngramServiceBinding(
            issuer="contextunity.router",
            service_id="contextunity.router",
            purpose="engram_consolidation",
            tenant_id=audience.tenant_id,
            producer_project_id=_PROJECT_ID,
            audience=audience,
        ),
    )


def _service_client(host: str, audience: ProjectEngramAudience | TenantEngramAudience) -> BrainClient:
    return BrainClient(
        host=host,
        token=_service_token(audience),
        tenant_id=audience.tenant_id,
        auth_backend=HmacBackend("platform", project_secret=PLATFORM_SECRET),
    )


@pytest.mark.asyncio
async def test_registered_default_model_cycle_correlates_brain_receipt_and_router_telemetry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    registration_signing_backend: Callable[[str], None],
) -> None:
    """One registered Router cycle joins safe telemetry to the Brain receipt."""
    if os.getenv("CU_ENGRAM_REAL_LLM") != "1" or os.getenv("CU_TEST_ALLOW_DOTENV") != "1":
        pytest.skip("real Engram evaluation requires explicit provider and dotenv opt-in")

    monkeypatch.setenv("CU_ROUTER_MEMORY_AUTO_EXTRACT_ENABLED", "0")
    monkeypatch.setenv("CU_ROUTER_MEMORY_ENGRAM_CONSOLIDATION_MAX_TARGETS_PER_TICK", "2")
    config = load_config()
    settings = config.memory.engram_consolidation
    assert settings.enabled
    assert settings.model_id is None
    assert settings.max_targets_per_tick == 2
    assert settings.effective_model_id(config.models.default_llm) == config.models.default_llm
    registration_signing_backend(_PROJECT_ID)

    db_path = tmp_path / "synthetic-engram.sqlite3"
    store = SqliteBrainStore(db_path=str(db_path), vector_dim=8)
    audience = ProjectEngramAudience(kind="project", tenant_id=TENANT_ID, project_id=_PROJECT_ID)
    source = await source_cell(
        store,
        user_id=None,
        visibility="tenant",
        scope_path=terminal_project_scope_path(tenant_id=TENANT_ID, project_id=_PROJECT_ID),
    )
    brain_config = engram_config()
    set_core_config(brain_config)
    try:
        async with brain_server(brain_service(store), brain_config) as host:
            async with brain_client(host, Permissions.BRAIN_WRITE, Permissions.ADMIN_WRITE) as admin:
                await admin.grant_engram_source(
                    GrantEngramSourceInput(
                        tenant_id=TENANT_ID,
                        audience_kind="project",
                        audience_id=_PROJECT_ID,
                        source_kind="cell_source",
                        source_id=str(source.source_id),
                        source_revision_id=str(source.revision_id),
                        expected_revision=0,
                    )
                )

            async with _service_client(host, audience) as client:
                now = datetime.now(UTC)
                selection = await client.select_engram_sources(
                    SelectEngramSourcesRequest(
                        audience=audience,
                        accepted_at_start=now - timedelta(seconds=settings.window_seconds),
                        accepted_at_end=now + timedelta(seconds=1),
                        max_source_refs=settings.max_source_refs,
                    )
                )
            # This exact assertion is the outbound data gate: no operator data enters the prompt.
            assert tuple(cell.content for cell in selection.cells) == (_SYNTHETIC_SOURCE_TEXT,)

            service = EngramConsolidationService(
                lambda: config,
                brain_client_factory=lambda _config, bound_audience, _producer_project_id: _service_client(
                    host, bound_audience
                ),
            )
            dispatcher = DispatcherService(engram_consolidation=service)
            router_server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=config)])
            router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, router_server)
            router_port = router_server.add_insecure_port("127.0.0.1:0")
            registered_keys_before = set(graph_registry.list_keys())
            await router_server.start()
            timer = None
            timer_task = None
            try:
                timer, timer_task = start_consolidation_timer_if_enabled(dispatcher, enabled=settings.enabled)
                assert timer is not None and timer_task is not None
                registration = RegistrationClient(f"127.0.0.1:{router_port}", TokenBuilder())
                platform_security = get_platform_config().security
                original_secret = platform_security.platform_secret
                try:
                    monkeypatch.setattr(platform_security, "platform_secret", config.security.platform_secret)
                    response = await registration.register(
                        {
                            "project_id": _PROJECT_ID,
                            "allowed_tenants": [TENANT_ID],
                            "default_graph": "registered-engram-live",
                            "graph": {
                                "registered-engram-live": {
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

                targets = dispatcher.active_engram_scopes()
                assert len(targets) == settings.max_targets_per_tick
                assert any(target.audience == audience for target in targets)
                with caplog.at_level("INFO", logger="contextunity.router.cortex.consolidation.service"):
                    await timer.run_once()
            finally:
                try:
                    if timer is not None and timer_task is not None:
                        await drain_consolidation_task(timer, timer_task, timeout_seconds=settings.timeout_seconds)
                finally:
                    await router_server.stop(5.0)
                    for graph_key in set(graph_registry.list_keys()) - registered_keys_before:
                        graph_registry.unregister(graph_key)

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
            completion_records = [
                record
                for record in caplog.records
                if record.name == "contextunity.router.cortex.consolidation.service"
                and record.msg == "Router Engram consolidation completed operation_id=%s status=%s"
            ]
            formatted_records = [ContextUnitFormatter(json_format=True).format(record) for record in completion_records]
            telemetry_records = [as_json_dict(json_loads(formatted)) for formatted in formatted_records]
            matching_telemetry = [
                entry for entry in telemetry_records if entry.get("operation_id") == str(receipt.operation_id)
            ]
            assert len(matching_telemetry) == 1
            telemetry = matching_telemetry[0]
            assert telemetry["operation_id"] == str(receipt.operation_id)
            assert telemetry["receipt_status"] == receipt.status
            assert telemetry["engram_id"] == str(receipt.engram_id)
            assert any(str(receipt.operation_id) in record.getMessage() for record in completion_records)
            assert all(_SYNTHETIC_SOURCE_TEXT not in formatted for formatted in formatted_records)
            assert all("A current project fact" not in formatted for formatted in formatted_records)
            auth = VerifiedAuthContext.from_token(
                _service_token(audience),
                "synthetic-engram-readback",
                project_binding=ProjectBound(_PROJECT_ID),
                active_tenant=TENANT_ID,
            )
            engram = await store.get_owned_engram(
                subject=EngramVerifiedSubject.from_auth_context(auth, tenant_id=TENANT_ID),
                owner=EngramOwner.from_audience(audience, producer_project_id=_PROJECT_ID),
                engram_id=str(receipt.engram_id),
            )
            assert engram is not None
            assert engram.markdown.strip()
    finally:
        reset_core_config()
