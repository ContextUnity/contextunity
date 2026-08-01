"""Terminal runtime evidence through Router, Brain, and Forge."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextToken, TokenBuilder
from contextunity.core.permissions import Permissions
from contextunity.core.signing import get_signing_backend
from contextunity.core.token_utils import serialize_token
from contextunity.core.types import is_json_dict
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import (
    finalize_runtime_evidence,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    RuntimeEvidenceSetup,
)
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload


class _TerminalFixtureInput(Protocol):
    graph_run_id: str


class _TerminalFixtureScenario(Protocol):
    input: _TerminalFixtureInput
    scenario_id: str


class _Phase4FixtureSet(Protocol):
    def by_key(self, key: str) -> _TerminalFixtureScenario: ...


def _load_phase4_fixture_set() -> _Phase4FixtureSet:
    fixture_package = Path(__file__).parents[1] / "fixtures" / "phase4"
    spec = importlib.util.spec_from_file_location(
        "contextunity_phase4_fixtures",
        fixture_package / "__init__.py",
        submodule_search_locations=[str(fixture_package)],
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Phase 4 fixture loader module is unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    loader = getattr(cast(ModuleType, module), "load_phase4_fixtures", None)
    if not isinstance(loader, Callable):
        raise RuntimeError("Phase 4 fixture loader callable is unavailable")
    typed_loader = cast(Callable[[], _Phase4FixtureSet], loader)
    return typed_loader()


_TERMINAL_FIXTURE = _load_phase4_fixture_set().by_key("terminal_outcome.success")
TENANT_ID = "test-project"
GRAPH_ID = "project:test-project:runtime-evidence-roundtrip"
RUN_ID = UUID(_TERMINAL_FIXTURE.input.graph_run_id)
TRACE_ID = UUID(_TERMINAL_FIXTURE.scenario_id)


def _runtime_setup() -> RuntimeEvidenceSetup:
    identity = ExecutionIdentity(
        tenant_id=TENANT_ID,
        principal_id="runtime-evidence-user",
        project_id=TENANT_ID,
        graph_id=GRAPH_ID,
        run_id=RUN_ID,
        trace_id=TRACE_ID,
        registration_hash=EvidenceHash("d" * 64),
    )
    recorder = RuntimeRunRecorder(
        identity,
        CorrelationContext(run_id=RUN_ID, trace_id=TRACE_ID),
    )
    return RuntimeEvidenceSetup(
        metadata={},
        callbacks=[recorder],
        auto_tracer=recorder,
        run_recorder=recorder,
        context_token=None,
    )


def _runtime_token(builder: TokenBuilder) -> ContextToken:
    return builder.mint_root(
        user_ctx={},
        permissions=(Permissions.TRACE_WRITE, Permissions.ADMIN_ALL),
        allowed_tenants=(TENANT_ID,),
        ttl_s=3600.0,
        agent_id="runtime-evidence-roundtrip",
    )


async def _assert_terminal_snapshot_roundtrip(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    *,
    include_control_verdict: bool = False,
) -> None:
    from contextunity.core.config import get_core_config
    from contextunity.core.sdk import BrainClient
    from contextunity.forge.data.brain_admin_client import BrainAdminClient
    from contextunity.router.core.config import (
        RouterConfig,
    )
    from contextunity.router.core.config import (
        reset_core_config as reset_router_config,
    )
    from contextunity.router.core.config import (
        set_core_config as set_router_config,
    )
    from contextunity.router.core.context import (
        reset_current_access_token,
        set_current_access_token,
    )

    token = _runtime_token(token_builder)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    monkeypatch.setenv(
        "CU_FORGE_MCP_BEARER",
        serialize_token(token, backend=get_signing_backend()),
    )
    set_router_config(RouterConfig(runtime_evidence_v1=True))
    core_config = get_core_config()
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")
    from contextunity.router.modules.tools import brain_trace_tools

    brain_client = BrainClient(host=brain_grpc_addr, token=token, tenant_id=TENANT_ID)
    brain_trace_tools._brain_clients[TENANT_ID] = brain_client
    brain_trace_tools._brain_client_token_ids[TENANT_ID] = token.token_id
    token_ref = set_current_access_token(token)
    metadata: ExecutionMetadata = {
        "project_id": TENANT_ID,
        "graph_name": GRAPH_ID,
        "session_id": "runtime-evidence-session",
    }
    setup = _runtime_setup()
    from contextunity.core.sdk.agentic_guidance import InvocationOrigin
    from contextunity.core.sdk.provider_usage import ProviderUsageDetails
    from contextunity.router.modules.models.agentic_guidance import (
        AgenticGuidancePolicy,
        default_agentic_guidance_release,
    )

    guidance_evidence = AgenticGuidancePolicy(default_agentic_guidance_release()).resolve(
        InvocationOrigin.GRAPH_LLM_NODE
    )
    model_attempt_id = uuid4()
    setup.run_recorder.record_model_start(
        model_attempt_id,
        operation_name="runtime-evidence-model",
        guidance_evidence=guidance_evidence,
    )
    setup.run_recorder.record_model_end(
        model_attempt_id,
        status="succeeded",
        input_tokens=12,
        output_tokens=5,
        cost_micros=321,
        provider_details=ProviderUsageDetails(
            schema_id="openai.responses.usage/v1",
            values={
                "openai.cached_input_tokens": 7,
                "openai.reasoning_output_tokens": 2,
            },
        ),
    )
    if include_control_verdict:
        setup.run_recorder.record_control_verdict(
            uuid4(),
            action="continue",
            reason="policy_continue",
            evidence_refs=("policy:" + "e" * 64, "verifier:node:verifier"),
        )

    try:
        snapshot = await finalize_runtime_evidence(
            setup=setup,
            failure=None,
            result={},
            token=token,
            tenant_id=TENANT_ID,
            params=ExecuteAgentPayload(agent_id=GRAPH_ID, input={}),
            metadata=metadata,
            effective_user_id=None,
            graph_name=GRAPH_ID,
            wall_ms=7,
            last_user_msg="",
            guard_result=None,
            execution_input={"messages": [], "metadata": metadata},
        )
    finally:
        reset_current_access_token(token_ref)
        reset_router_config()

    assert snapshot is not None
    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        search_result = await forge_client.admin_search_traces(
            tenant_id=TENANT_ID,
            hours=None,
            limit=10,
        )
        traces = search_result.get("traces")
        assert isinstance(traces, list)
        matching_traces = [trace for trace in traces if is_json_dict(trace) and trace.get("id") == str(TRACE_ID)]
        assert len(matching_traces) == 1
        trace_summary = matching_traces[0]
        assert is_json_dict(trace_summary)
        persisted_trace_id = trace_summary.get("id")
        assert isinstance(persisted_trace_id, str)
        detail = await forge_client.admin_get_trace_details(persisted_trace_id)
    await brain_client.close()
    brain_trace_tools._brain_clients.pop(TENANT_ID, None)
    brain_trace_tools._brain_client_token_ids.pop(TENANT_ID, None)
    assert detail is not None
    assert persisted_trace_id == str(TRACE_ID)
    assert detail["graph_run_id"] == str(RUN_ID)
    assert detail["trace_schema_version"] == (
        "contextunity.execution-trace/v5" if include_control_verdict else "contextunity.execution-trace/v3"
    )
    assert detail["terminal_status"] == "succeeded"
    assert detail["terminal_reason"] == "verified_success"
    assert isinstance(detail["payload_digest"], str)
    assert detail["project_id"] == TENANT_ID
    assert detail["registration_hash"] == "d" * 64
    token_usage = detail.get("token_usage")
    assert is_json_dict(token_usage)
    assert token_usage == {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321}
    steps = detail.get("steps")
    assert isinstance(steps, list)
    assert steps[0]["usage"]["provider_details"] == {
        "schema_id": "openai.responses.usage/v1",
        "values": {
            "openai.cached_input_tokens": 7,
            "openai.reasoning_output_tokens": 2,
        },
    }
    if include_control_verdict:
        assert steps[1]["kind"] == "control"
        assert steps[1]["control_action"] == "continue"
        assert steps[1]["control_reason"] == "policy_continue"
    persisted_metadata = detail.get("metadata")
    assert is_json_dict(persisted_metadata)
    assert persisted_metadata["project_id"] == TENANT_ID
    assert persisted_metadata["registration_hash"] == "d" * 64

    from contextunity.forge.dashboard.pages.builders import _enrich_trace_for_display
    from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context

    assert _enrich_trace_for_display(detail, service="") is True
    assert detail["cost_usd"] == "0.000321"
    assert detail["total_tokens"] == 17
    forge_detail = build_trace_detail_context(detail, persisted_trace_id)
    assert forge_detail["cost_usd"] == 0.000321
    assert forge_detail["trace"] is not None
    assert forge_detail["trace"]["total_tokens"] == 17
    assert forge_detail["trace"]["total_usd"] == 0.000321


@pytest.mark.asyncio
async def test_terminal_snapshot_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(brain_grpc_addr, token_builder, monkeypatch)


@pytest.mark.asyncio
async def test_router_censor_trace_v5_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(
        brain_grpc_addr,
        token_builder,
        monkeypatch,
        include_control_verdict=True,
    )


@pytest.mark.integration_live
@pytest.mark.asyncio
async def test_terminal_snapshot_round_trips_through_postgres_brain_to_forge(
    brain_grpc_addr_postgres: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(
        brain_grpc_addr_postgres,
        token_builder,
        monkeypatch,
    )
