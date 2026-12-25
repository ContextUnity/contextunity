"""Public ``ExecuteTool`` outcomes persisted through the real Brain trace RPC."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Literal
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
from contextunity.core.config import get_core_config
from contextunity.core.config.models import RedisConfig
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.execution_trace_artifacts import (
    ExecutionTraceArtifactLifecycleProfile,
    ProtectedModelIOSettings,
)
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import JsonDict, JsonValue
from contextunity.forge.data.brain_admin_client import BrainAdminClient
from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.modules.models.pricing import get_default_model, get_model_price
from contextunity.router.service.payloads import ExecuteToolPayload

from tests.integration_inproc.router.harness import RouterHarness
from tests.integration_inproc.runtime_evidence_trace_support import (
    TENANT_ID,
    rows_with_id,
    runtime_token,
    search_trace_rows,
    set_forge_bearer,
    trace_detail,
)

if TYPE_CHECKING:
    from contextunity.core.router_pb2_grpc import RouterServiceAsyncStub

_CANARY = "execute-tool-private-subject"


def _tool_trace_token(
    builder: TokenBuilder,
    *,
    include_trace_write: bool,
    user_id: str | None = "tool-trace-user",
) -> ContextToken:
    permissions = [Permissions.ROUTER_EXECUTE_TOOL]
    if include_trace_write:
        permissions.append(Permissions.TRACE_WRITE)
    return builder.mint_root(
        user_ctx={},
        permissions=tuple(permissions),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id=user_id,
        ttl_s=3600.0,
        agent_id="tool-trace-caller",
    )


def _configure_tool_runtime(monkeypatch: pytest.MonkeyPatch, brain_addr: str) -> str:
    """Install runtime evidence with protected model I/O; return the catalog model key."""
    model_key = get_default_model(model_type="llm", tier="balanced")
    model_entry = get_model_price(model_key)
    assert model_entry is not None
    router_config = RouterConfig.model_validate(
        {"runtime_evidence_v1": True, model_entry.provider: {"api_key": "test-catalog-api-key"}}
    )
    protected_io = ProtectedModelIOSettings(
        protector="shield_rpc",
        lifecycle_profiles=(
            ExecutionTraceArtifactLifecycleProfile(profile_id="trace-artifacts-standard", hot_for_days=1),
        ),
    )
    export = router_config.observability_export.model_copy(update={"protected_model_io": protected_io})
    set_core_config(router_config.model_copy(update={"observability_export": export}))
    core_config = get_core_config()
    monkeypatch.setattr(core_config, "local_mode", True)
    monkeypatch.setattr(core_config, "redis", RedisConfig(enabled=False))
    monkeypatch.setattr(core_config, "brain_url", brain_addr)
    monkeypatch.setattr(core_config.security, "platform_secret", "test-secret-1234")
    monkeypatch.setattr(core_config.security, "project_secret", "")
    return model_key


def _classify_bundle(model_key: str, capture_policy: str | None) -> JsonDict:
    observability: JsonDict = (
        {"tracing": {"model_io": {"capture": "brain_protected", "failure_policy": capture_policy}}}
        if capture_policy is not None
        else {}
    )
    return {
        "project_id": TENANT_ID,
        "allowed_tenants": [TENANT_ID],
        "graph": {},
        "tools": {
            "classify": {
                "tool": "platform:classify",
                "instructions": "Classify the supplied subject.",
                "model": model_key,
            }
        },
        "policy": {},
        "observability": observability,
    }


async def _register_classify_tool(
    router: RouterHarness, token_builder: TokenBuilder, model_key: str, capture_policy: str | None
) -> str:
    register_token = token_builder.mint_root(
        user_ctx={},
        permissions=(f"tools:register:{TENANT_ID}",),
        project_binding=ProjectBound(TENANT_ID),
        allowed_tenants=(TENANT_ID,),
        user_id="tool-trace-registerer",
        ttl_s=3600.0,
    )
    response = await router.register_manifest(_classify_bundle(model_key, capture_policy), token=register_token)
    return get_str(response, "status") or ""


async def _execute_classify(
    stub: RouterServiceAsyncStub, *, trace_id: UUID, token: ContextToken, options: JsonValue
) -> contextunit_pb2.ContextUnit:
    request = ContextUnit(
        trace_id=trace_id,
        payload=ExecuteToolPayload(
            tool_name="classify",
            project_id=TENANT_ID,
            payload={"classification_request": {"subject": _CANARY, "options": options}},
        ).model_dump(),
    ).to_protobuf(contextunit_pb2)
    return await stub.ExecuteTool(
        request, metadata=create_grpc_metadata_with_token(token, backend=get_signing_backend())
    )


def _assert_redacted_tool_trace(detail: JsonDict, *, trace_id: UUID, user_id: str | None) -> None:
    assert get_str(detail, "id") == str(trace_id)
    assert get_str(detail, "terminal_status") == "succeeded"
    assert get_str(detail, "project_id") == TENANT_ID
    # Brain's admin projection renders the nullable trace user as an empty string.
    assert detail.get("user_id") == (user_id or "")
    assert get_str(detail, "graph_name") == "tool:classify"
    persisted_metadata = get_json_dict(detail, "metadata")
    assert get_str(persisted_metadata, "project_id") == TENANT_ID
    assert get_str(persisted_metadata, "registration_hash")
    prompt_evidence = get_json_dict_list(detail, "prompt_evidence")
    assert prompt_evidence
    assert all(get_str(item, "redacted_preview") == USER_PROMPT_REDACTED_PREVIEW for item in prompt_evidence)
    assert _CANARY not in json.dumps(detail, sort_keys=True)


async def _call_tool_as_writer_then_reader(
    router: RouterHarness,
    token_builder: TokenBuilder,
    *,
    user_id: str | None,
    capture_denied: bool,
    trace_ids: tuple[UUID, UUID],
) -> None:
    """A denied capture rejects the writer; otherwise a caller without trace:write fails."""
    success_trace_id, denied_trace_id = trace_ids
    success_token = _tool_trace_token(token_builder, include_trace_write=True, user_id=user_id)
    assert success_token.user_id == user_id
    async with router.stub() as stub:
        if capture_denied:
            with pytest.raises(grpc.aio.AioRpcError) as capture_call:
                await _execute_classify(stub, trace_id=success_trace_id, token=success_token, options="invalid-options")
            assert capture_call.value.code() == grpc.StatusCode.PERMISSION_DENIED
            return
        response = await _execute_classify(stub, trace_id=success_trace_id, token=success_token, options=[])
        assert "output" in ContextUnit.from_protobuf(response).payload
        tool_only_token = _tool_trace_token(token_builder, include_trace_write=False, user_id=user_id)
        with pytest.raises(grpc.aio.AioRpcError) as denied_call:
            await _execute_classify(stub, trace_id=denied_trace_id, token=tool_only_token, options=[])
        assert denied_call.value.code() == grpc.StatusCode.INTERNAL
        denied_details = denied_call.value.details()
        assert denied_details is not None
        assert "TRACE_PERSISTENCE_UNAVAILABLE" in denied_details


@pytest.mark.integration
@pytest.mark.inproc
@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("user_id", "capture_policy"),
    (
        pytest.param("tool-trace-user", None, id="user"),
        pytest.param(None, None, id="service"),
        pytest.param(None, "required", id="service-required-capture-denied"),
        pytest.param(None, "best_effort", id="service-best-effort-capture-denied"),
    ),
)
async def test_execute_tool_rpc_persists_redacted_trace_and_requires_trace_write(
    brain_grpc_addr: str,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
    monkeypatch: pytest.MonkeyPatch,
    user_id: str | None,
    capture_policy: Literal["required", "best_effort"] | None,
) -> None:
    """Persist public ExecuteTool outcomes through the real Brain trace RPC."""
    success_trace_id, denied_trace_id = uuid4(), uuid4()
    capture_denied = user_id is None and capture_policy is not None
    monkeypatch.setenv("CU_BRAIN_GRPC_URL", brain_grpc_addr)
    set_forge_bearer(monkeypatch, runtime_token(token_builder))
    async with RouterHarness(config=router_permission_config, redis_mode="disabled") as router:
        model_key = _configure_tool_runtime(monkeypatch, brain_grpc_addr)
        try:
            assert await _register_classify_tool(router, token_builder, model_key, capture_policy) == "ok"
            trace_ids = (success_trace_id, denied_trace_id)
            await _call_tool_as_writer_then_reader(
                router, token_builder, user_id=user_id, capture_denied=capture_denied, trace_ids=trace_ids
            )
        finally:
            reset_core_config()

    async with BrainAdminClient(host=brain_grpc_addr) as forge_client:
        rows = await search_trace_rows(forge_client, limit=20)
        success_matches = rows_with_id(rows, str(success_trace_id))
        assert rows_with_id(rows, str(denied_trace_id)) == []
        if capture_denied:
            assert success_matches == []
            return
        assert len(success_matches) == 1
        detail = await trace_detail(forge_client, get_str(success_matches[0], "id"))

    _assert_redacted_tool_trace(detail, trace_id=success_trace_id, user_id=user_id)
