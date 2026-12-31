"""Terminal runtime evidence through Router, Brain, and Forge."""

from __future__ import annotations

from pathlib import Path
from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core import tokens as core_tokens
from contextunity.core.config import get_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.narrowing import as_int
from contextunity.core.parsing import json_loads
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.agentic_guidance import InvocationOrigin
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.sdk.provider_usage import ProviderUsageDetails
from contextunity.core.tokens import ProjectBound, is_canonical_token_id, mint_service_token
from contextunity.core.types import JsonDict, is_json_dict, is_object_list
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context
from contextunity.forge.data.brain_admin_client import BrainAdminClient
from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.pricing import get_default_model, get_model_price
from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
    TerminalTraceSnapshot,
)
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.modules.tools.brain_trace_tools import get_brain_trace_client
from contextunity.router.service.mixins.execution.runtime_evidence_finalizer import finalize_runtime_evidence
from contextunity.router.service.mixins.execution.runtime_evidence_identity import (
    resolve_runtime_evidence_identity,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import RuntimeEvidenceSetup
from contextunity.router.service.mixins.execution.types import ExecutionMetadata
from contextunity.router.service.payloads import ExecuteAgentPayload, ExecuteToolPayload

from tests.integration_inproc.router.harness import RouterHarness
from tests.integration_inproc.runtime_evidence_trace_support import (
    TENANT_ID,
    rows_with_id,
    runtime_token,
    search_trace_rows,
    set_forge_bearer,
    trace_detail,
)

GRAPH_ID = "project:test-project:runtime-evidence-roundtrip"


def _terminal_run_and_trace_ids() -> tuple[UUID, UUID]:
    path = Path(__file__).resolve().parents[1] / "fixtures" / "phase4" / "scenarios_seed_44.json"
    payload = json_loads(path.read_text(encoding="utf-8"))
    if not is_json_dict(payload):
        raise TypeError("Phase 4 scenarios fixture must be a JSON object")
    scenarios = payload.get("scenarios")
    if not is_object_list(scenarios):
        raise TypeError("Phase 4 scenarios fixture must contain a scenarios list")
    for row in scenarios:
        if not is_json_dict(row):
            continue
        if get_str(row, "key") != "terminal_outcome.success":
            continue
        scenario_id = get_str(row, "scenario_id")
        inputs = row.get("input")
        if not scenario_id or not is_json_dict(inputs):
            raise TypeError("terminal_outcome.success identity fields must be strings")
        graph_run_id = get_str(inputs, "graph_run_id")
        if not graph_run_id:
            raise TypeError("terminal_outcome.success graph_run_id must be a string")
        return UUID(graph_run_id), UUID(scenario_id)
    raise KeyError("terminal_outcome.success")


RUN_ID, TRACE_ID = _terminal_run_and_trace_ids()


@pytest.fixture(autouse=True)
def isolate_service_token_cache(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(core_tokens, "_service_token_cache", {})


def _service_token() -> ContextToken:
    """Issue a userless service principal through the production minting path."""
    return mint_service_token(
        "runtime-evidence-service",
        permissions=(Permissions.TRACE_WRITE, Permissions.ADMIN_ALL),
        allowed_tenants=(TENANT_ID,),
        project_binding=ProjectBound(TENANT_ID),
    )


def _runtime_setup(token: ContextToken) -> tuple[RuntimeEvidenceSetup, RuntimeRunRecorder]:
    resolved, _ = resolve_runtime_evidence_identity(
        token=token, tenant_id=TENANT_ID, project_id=TENANT_ID, graph_id=GRAPH_ID, trace_id=TRACE_ID
    )
    identity = ExecutionIdentity(
        tenant_id=TENANT_ID,
        principal_id=resolved.principal_id,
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
    setup = RuntimeEvidenceSetup(
        metadata={},
        callbacks=[recorder],
        auto_tracer=recorder,
        run_recorder=recorder,
        context_token=None,
    )
    return setup, recorder


def _record_run(recorder: RuntimeRunRecorder, *, include_control_verdict: bool) -> None:
    """One successful model attempt, optionally followed by a control verdict."""
    guidance_evidence = AgenticGuidancePolicy(default_agentic_guidance_release()).resolve(
        InvocationOrigin.GRAPH_LLM_NODE
    )
    model_attempt_id = uuid4()
    recorder.record_model_start(
        model_attempt_id,
        operation_name="runtime-evidence-model",
        guidance_evidence=guidance_evidence,
    )
    recorder.record_model_end(
        model_attempt_id,
        status="succeeded",
        input_tokens=12,
        output_tokens=5,
        cost_micros=321,
        provider_details=ProviderUsageDetails(
            schema_id="openai.responses.usage/v1",
            values={"openai.cached_input_tokens": 7, "openai.reasoning_output_tokens": 2},
        ),
    )
    if include_control_verdict:
        recorder.record_control_verdict(
            uuid4(),
            action="continue",
            reason="policy_continue",
            evidence_refs=("policy:" + "e" * 64, "verifier:node:verifier"),
        )


def _configure_runtime(
    monkeypatch: pytest.MonkeyPatch, brain_addr: str, token: ContextToken, *, config: RouterConfig | None = None
) -> None:
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_addr)
    set_forge_bearer(monkeypatch, token)
    set_core_config(config or RouterConfig(runtime_evidence_v1=True))
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "brain_url", brain_addr)
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")


async def _finalize_run(token: ContextToken, *, include_control_verdict: bool) -> TerminalTraceSnapshot | None:
    """Persist one recorded run through the production runtime-evidence finalizer."""
    token_ref = set_current_access_token(token)
    metadata: ExecutionMetadata = {
        "project_id": TENANT_ID,
        "graph_name": GRAPH_ID,
        "session_id": "runtime-evidence-session",
    }
    setup, recorder = _runtime_setup(token)
    _record_run(recorder, include_control_verdict=include_control_verdict)
    try:
        snapshot = await finalize_runtime_evidence(
            setup=setup,
            failure=None,
            result={},
            token=token,
            tenant_id=TENANT_ID,
            params=ExecuteAgentPayload(agent_id=GRAPH_ID, input={}),
            metadata=metadata,
            effective_user_id=token.user_id,
            graph_name=GRAPH_ID,
            wall_ms=7,
            last_user_msg="",
            guard_result=None,
            execution_input={"messages": [], "metadata": metadata},
        )
        brain_client = get_brain_trace_client(TENANT_ID)
        await brain_client.close()
    finally:
        reset_current_access_token(token_ref)
        reset_core_config()
    return snapshot


def _assert_terminal_detail(detail: JsonDict) -> None:
    assert get_str(detail, "graph_run_id") == str(RUN_ID)
    assert get_str(detail, "trace_schema_version") == "contextunity.execution-trace/v1"
    assert get_str(detail, "terminal_status") == "succeeded"
    assert get_str(detail, "terminal_reason") == "verified_success"
    assert isinstance(detail["payload_digest"], str)
    assert get_str(detail, "project_id") == TENANT_ID
    assert get_str(detail, "registration_hash") == "d" * 64
    token_usage = get_json_dict(detail, "token_usage")
    assert token_usage == {"input_tokens": 12, "output_tokens": 5, "cost_micros": 321}
    persisted_metadata = get_json_dict(detail, "metadata")
    assert get_str(persisted_metadata, "project_id") == TENANT_ID
    assert get_str(persisted_metadata, "registration_hash") == "d" * 64


def _assert_terminal_steps(detail: JsonDict, *, include_control_verdict: bool) -> None:
    steps = get_json_dict_list(detail, "steps")
    assert steps
    usage = get_json_dict(steps[0], "usage")
    assert get_json_dict(usage, "provider_details") == {
        "schema_id": "openai.responses.usage/v1",
        "values": {"openai.cached_input_tokens": 7, "openai.reasoning_output_tokens": 2},
    }
    if include_control_verdict:
        assert get_str(steps[1], "kind") == "control"
        assert get_str(steps[1], "control_action") == "continue"
        assert get_str(steps[1], "control_reason") == "policy_continue"


async def _assert_terminal_snapshot_roundtrip(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    *,
    include_control_verdict: bool = False,
    service_principal: bool = False,
) -> None:
    token = _service_token() if service_principal else runtime_token(token_builder)
    _configure_runtime(monkeypatch, brain_grpc_addr, token)
    snapshot = await _finalize_run(token, include_control_verdict=include_control_verdict)
    assert snapshot is not None
    # Userless principals are the verified UUIDv4 token ID and never become a trace user.
    assert token.user_id is None
    assert is_canonical_token_id(snapshot.identity.principal_id)
    assert snapshot.identity.principal_id == token.token_id
    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        matching_traces = rows_with_id(await search_trace_rows(forge_client, limit=10), str(TRACE_ID))
        assert len(matching_traces) == 1
        persisted_trace_id = get_str(matching_traces[0], "id")
        detail = await trace_detail(forge_client, persisted_trace_id)
    assert persisted_trace_id == str(TRACE_ID)
    _assert_terminal_detail(detail)
    # Brain's admin projection renders the nullable trace user as an empty string.
    assert detail.get("user_id") == ""
    _assert_terminal_steps(detail, include_control_verdict=include_control_verdict)

    forge_detail = build_trace_detail_context(detail, persisted_trace_id)
    assert forge_detail["cost_usd"] == 0.000321
    displayed = forge_detail["trace"]
    assert displayed is not None
    assert as_int(displayed.get("total_tokens")) == 17
    assert displayed.get("total_usd") == 0.000321


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_terminal_snapshot_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(brain_grpc_addr, token_builder, monkeypatch)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_router_censor_trace_v1_round_trips_through_sqlite_brain_to_forge(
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


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
async def test_userless_service_principal_trace_round_trips_through_sqlite_brain_to_forge(
    brain_grpc_addr: str,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    await _assert_terminal_snapshot_roundtrip(brain_grpc_addr, token_builder, monkeypatch, service_principal=True)


@pytest.mark.asyncio
@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.parametrize("failure_policy", ["required", "best_effort"])
async def test_execute_tool_denies_protected_capture_for_a_service_token_before_execution(
    brain_grpc_addr: str,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    failure_policy: str,
) -> None:
    """A verified userless SERVICE token cannot run a protected-capture tool."""
    token = mint_service_token(
        "protected-capture-service",
        permissions=(Permissions.ROUTER_EXECUTE_TOOL, Permissions.TRACE_WRITE),
        allowed_tenants=(TENANT_ID,),
        project_binding=ProjectBound(TENANT_ID),
    )
    registrar = token_builder.mint_root(
        user_ctx={},
        permissions=(f"tools:register:{TENANT_ID}",),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id="tool-trace-registerer",
        ttl_s=3600.0,
    )
    trace_id = uuid4()
    request = ContextUnit(
        trace_id=trace_id,
        payload=ExecuteToolPayload(
            tool_name="classify",
            project_id=TENANT_ID,
            payload={"classification_request": {"subject": "private", "options": "invalid-options"}},
        ).model_dump(),
    ).to_protobuf(contextunit_pb2)
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    async with RouterHarness(config=router_permission_config, redis_mode="disabled") as router:
        model_key = get_default_model(model_type="llm", tier="balanced")
        model_entry = get_model_price(model_key)
        assert model_entry is not None
        bundle: JsonDict = {
            "project_id": TENANT_ID,
            "allowed_tenants": [TENANT_ID],
            "graph": {},
            "tools": {"classify": {"tool": "platform:classify", "instructions": "Classify.", "model": model_key}},
            "policy": {},
            "observability": {
                "tracing": {"model_io": {"capture": "brain_protected", "failure_policy": failure_policy}}
            },
        }
        protected_config = RouterConfig.model_validate(
            {
                "runtime_evidence_v1": True,
                model_entry.provider: {"api_key": "test-catalog-api-key"},
                "observability_export": {
                    "protected_model_io": {
                        "protector": "shield_rpc",
                        "lifecycle_profiles": [{"profile_id": "trace-artifacts-standard", "hot_for_days": 1}],
                    }
                },
            }
        )
        _configure_runtime(monkeypatch, brain_grpc_addr, runtime_token(token_builder), config=protected_config)
        monkeypatch.setattr(get_core_config(), "local_mode", True)
        monkeypatch.setattr(get_core_config(), "redis", RedisConfig(enabled=False))
        try:
            assert get_str(await router.register_manifest(bundle, token=registrar), "status") == "ok"
            async with router.stub() as stub:
                with pytest.raises(grpc.aio.AioRpcError) as denied:
                    await stub.ExecuteTool(
                        request, metadata=create_grpc_metadata_with_token(token, backend=get_signing_backend())
                    )
                assert denied.value.code() == grpc.StatusCode.PERMISSION_DENIED
        finally:
            reset_core_config()

    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        assert rows_with_id(await search_trace_rows(forge_client, limit=10), str(trace_id)) == []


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
