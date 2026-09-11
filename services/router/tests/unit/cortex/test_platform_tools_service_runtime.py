"""Composed runtime contracts for registered Worker and Shield platform nodes."""

from __future__ import annotations

from collections.abc import Iterator
from hashlib import sha256
from uuid import uuid4

import pytest
from contextunity.core import sdk as core_sdk
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.engram_cache import engram_cache_key
from contextunity.core.engrams import (
    EngramDependencyReceipt,
    EngramEligibilityDecision,
    EngramEvidenceUuidRef,
    EngramGovernanceState,
    EngramKind,
    EngramMaterializationState,
    EngramProvenanceReceipt,
    EngramRecord,
)
from contextunity.core.exceptions import PlatformServiceError, SecurityError
from contextunity.core.search_cells import SearchScope
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.core.types import JsonDict

from contextunity.router.cortex.compiler.node_executors.platform import make_platform_node
from contextunity.router.cortex.compiler.types import coerce_compiler_node_spec
from contextunity.router.cortex.types import GraphState, NodeFunc, require_graph_state

from .platform_tools_service_runtime_support import PlatformSdkBoundary


@pytest.fixture()
def public_platform_sdk(monkeypatch: pytest.MonkeyPatch) -> PlatformSdkBoundary:
    """Compose registered tools through the public external SDK constructors."""
    boundary = PlatformSdkBoundary()
    monkeypatch.setattr(core_sdk, "BrainClient", boundary.brain_client)
    monkeypatch.setattr(core_sdk, "WorkerClient", boundary.worker_client)
    monkeypatch.setattr(core_sdk, "ShieldClient", boundary.shield_client)
    return boundary


@pytest.fixture(autouse=True)
def verified_router_identity() -> Iterator[None]:
    """Supply the verified project identity used to mint attenuated SDK tokens."""
    token = ContextToken(
        token_id="verified-router",
        user_id="test-user",
        project_binding=ProjectBound("test-project"),
        allowed_tenants=("token-tenant",),
        permissions=("admin:all", "shield:scan", "worker:execute"),
    )
    set_auth_context(VerifiedAuthContext.from_token(token, "verified-router-token"))
    try:
        yield
    finally:
        reset_auth_context()


def platform_token(*permissions: str, tenant_id: str = "token-tenant") -> ContextToken:
    """Create the signed capability consumed by platform-node scope checks."""
    return ContextToken(
        token_id="platform-runtime",
        user_id="test-user",
        allowed_tenants=(tenant_id,),
        permissions=permissions,
    )


def platform_state(
    *,
    token: ContextToken,
    tenant_id: str = "state-tenant",
    workflow_id: str = "",
    final_output: str = "",
) -> GraphState:
    """Build typed state while keeping token tenant authoritative over state."""
    return require_graph_state(
        {
            "tenant_id": tenant_id,
            "workflow_id": workflow_id,
            "final_output": final_output,
            "messages": [],
            "metadata": {"project_id": "test-project", "project_config": {}},
            "dynamic": {},
            "__token__": token,
        }
    )


def registered_node(binding: str, tool_config: JsonDict) -> NodeFunc:
    """Build the public registry and node-composition seam for one binding."""
    return make_platform_node(
        coerce_compiler_node_spec(
            {
                "name": binding,
                "type": "tool",
                "tool_binding": binding,
                "tool_kind": "platform",
                "config": {"tool_config": tool_config},
            }
        ),
        {},
    )


def assert_attenuated_service_token(token: ContextToken, tenant_id: str) -> None:
    """Assert the SDK receives Router's narrow service capability, not caller authority."""
    assert token.allowed_tenants == (tenant_id,)
    assert isinstance(token.project_binding, ProjectBound)
    assert token.project_binding.project_id == "test-project"
    assert token.permissions == (
        "brain:read",
        "brain:write",
        "memory:read",
        "memory:write",
        "trace:write",
        "worker:execute",
    )
    assert not token.has_permission("admin:all")
    assert not token.has_permission("shield:scan")


def _engram_record() -> EngramRecord:
    linked_cell_id = uuid4()
    evidence_id = uuid4()
    content_hash = sha256(b"# Authorized runbook").hexdigest()
    source_hash = "b" * 64
    dependency = EngramDependencyReceipt(
        cell_id=linked_cell_id,
        content_hash="sha256:" + content_hash,
        source_id=evidence_id,
        source_revision_id=uuid4(),
        manifest_hash="sha256:" + source_hash,
        scope_path="system",
        visibility="tenant",
        owner_user_id="test-user",
    )
    provenance = EngramProvenanceReceipt(
        source_hash=source_hash,
        dependency_hash=source_hash,
        dependency_ids=(str(linked_cell_id),),
        dependencies=(dependency,),
        scope=SearchScope(mode="exact", path="system"),
        visibility="tenant",
    )
    return EngramRecord(
        engram_id=uuid4(),
        revision=1,
        kind=EngramKind("runbook"),
        markdown="# Authorized runbook",
        content_hash=content_hash,
        source_hash=source_hash,
        materialization_state=EngramMaterializationState("active"),
        governance_state=EngramGovernanceState("provisional"),
        eligibility=EngramEligibilityDecision(
            eligible=True, reason="approved", policy_version="test-policy"
        ),
        submitted_confidence=0.8,
        effective_confidence=0.5,
        cap_policy_version="test-cap-policy",
        scope_path="system",
        visibility="tenant",
        cache_key=engram_cache_key(
            content_hash=content_hash,
            source_hash=source_hash,
            scope=provenance.scope,
            visibility="tenant",
            source_visibility="tenant",
            redaction_status="not_redacted",
            source_type="manual",
            reviewer_state="not_required",
        ),
        cache_scope=provenance.scope,
        linked_cell_ids=(linked_cell_id,),
        evidence_refs=(EngramEvidenceUuidRef(kind="brain_cell", id=evidence_id),),
        provenance=provenance,
    )


@pytest.mark.asyncio
async def test_registered_worker_start_preserves_request_response_and_token_tenant(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    result = await registered_node(
        "worker_start_workflow",
        {
            "workflow_type": "demo",
            "task_queue": "tenant-tasks",
            "timeout_seconds": 42,
            "args": {"job": 7},
        },
    )(platform_state(token=platform_token("worker:execute")), {})

    assert result["final_output"] == {"workflow_id": "wf-1", "started": True}
    assert public_platform_sdk.worker_tenants == ["token-tenant"]
    assert_attenuated_service_token(public_platform_sdk.worker_tokens[0], "token-tenant")
    assert public_platform_sdk.worker_calls == [
        {
            "operation": "start_workflow",
            "workflow_type": "demo",
            "task_queue": "tenant-tasks",
            "args": [{"job": 7}],
            "timeout_seconds": 42,
            "provenance": ["router:platform_tool:worker_start_workflow"],
        }
    ]


@pytest.mark.asyncio
async def test_registered_brain_get_engram_preserves_token_and_returns_ordinary_result(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    initial_record = _engram_record()
    fresh_content_hash = sha256(b"# Fresh authorized runbook").hexdigest()
    fresh_record = initial_record.model_copy(
        update={
            "revision": 2,
            "markdown": "# Fresh authorized runbook",
            "content_hash": fresh_content_hash,
            "source_hash": "c" * 64,
        }
    )
    public_platform_sdk.brain_responses = [initial_record, fresh_record]
    caller_token = platform_token("brain:read")
    engram_id = str(uuid4())

    result = await registered_node(
        "brain_get_engram",
        {"engram_id": engram_id, "scope": {"mode": "exact", "path": "system"}},
    )(platform_state(token=caller_token), {})

    expected_record = fresh_record.model_dump(mode="json")
    expected_envelope = {"kind": "markdown", "markdown": expected_record}
    assert result["final_output"] == expected_envelope
    assert result["intermediate_results"] == {"brain_get_engram": expected_envelope}
    assert result["_last_node"] == "brain_get_engram"
    assert public_platform_sdk.brain_tenants == ["token-tenant"]
    assert public_platform_sdk.brain_tokens == [caller_token]
    assert public_platform_sdk.brain_get_ids == [engram_id, engram_id]
    assert public_platform_sdk.brain_get_scopes == [
        SearchScope(mode="exact", path="system"),
        SearchScope(mode="exact", path="system"),
    ]
    assert "memory" not in result


@pytest.mark.asyncio
async def test_registered_worker_status_prefers_explicit_workflow_and_denies_execute_only_token(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    result = await registered_node("worker_get_status", {"workflow_id": "configured-workflow"})(
        platform_state(token=platform_token("worker:read"), workflow_id="state-workflow"), {}
    )

    assert result["final_output"] == {"status": "running"}
    assert public_platform_sdk.worker_calls == [
        {"operation": "get_task_status", "workflow_id": "configured-workflow"}
    ]
    public_platform_sdk.worker_calls.clear()
    public_platform_sdk.worker_tenants.clear()

    with pytest.raises(SecurityError, match="worker:read"):
        await registered_node("worker_get_status", {})(
            platform_state(token=platform_token("worker:execute"), workflow_id="wf-2"), {}
        )

    assert public_platform_sdk.worker_calls == []
    assert public_platform_sdk.worker_tenants == []


@pytest.mark.asyncio
async def test_registered_worker_status_uses_state_workflow_id_when_config_is_empty(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    result = await registered_node("worker_get_status", {})(
        platform_state(token=platform_token("worker:read"), workflow_id="state-workflow"), {}
    )

    assert result["final_output"] == {"status": "running"}
    assert public_platform_sdk.worker_calls == [
        {"operation": "get_task_status", "workflow_id": "state-workflow"}
    ]
    assert_attenuated_service_token(public_platform_sdk.worker_tokens[0], "token-tenant")


@pytest.mark.asyncio
async def test_registered_worker_schedule_uses_token_tenant_and_preserves_contract(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    result = await registered_node(
        "worker_register_schedules",
        {
            "schedule_name": "nightly",
            "cron_expression": "0 0 * * *",
            "workflow_type": "sync",
        },
    )(platform_state(token=platform_token("worker:execute")), {})

    assert result["final_output"] == {"registered": True, "registered_count": 1}
    assert public_platform_sdk.worker_tenants == ["token-tenant"]
    assert_attenuated_service_token(public_platform_sdk.worker_tokens[0], "token-tenant")
    assert public_platform_sdk.worker_calls[0] == {
        "operation": "register_schedules",
        "project_id": "token-tenant",
        "schedules": [
            {
                "schedule_id": "nightly",
                "workflow_name": "sync",
                "workflow_class": None,
                "task_queue": "token-tenant-tasks",
                "cron": "0 0 * * *",
            }
        ],
        "provenance": ["router:platform_tool:worker_register_schedules"],
    }


@pytest.mark.asyncio
async def test_registered_worker_code_preserves_code_contract(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    result = await registered_node(
        "worker_execute_code",
        {"language": "python", "timeout_seconds": 12, "sandbox": True},
    )(platform_state(token=platform_token("worker:execute"), final_output="print('ok')"), {})

    assert result["final_output"] == {"stdout": "ok"}
    assert_attenuated_service_token(public_platform_sdk.worker_tokens[0], "token-tenant")
    assert public_platform_sdk.worker_calls == [
        {
            "operation": "execute_code",
            "code": "print('ok')",
            "language": "python",
            "timeout_seconds": 12,
            "sandbox": True,
        }
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        {"allowed": False, "blocked": True, "reason": "prompt injection"},
        {"allowed": False, "blocked": False},
    ],
)
async def test_registered_shield_scan_fails_closed_when_not_allowed_or_blocked(
    public_platform_sdk: PlatformSdkBoundary,
    response: JsonDict,
) -> None:
    public_platform_sdk.shield_response = response

    result = await registered_node("shield_scan", {})(
        platform_state(token=platform_token("shield:scan"), final_output="bad prompt"), {}
    )

    assert result["final_output"] == {"scan_result": response, "safe": False}
    assert public_platform_sdk.shield_tenants == ["token-tenant"]
    assert_attenuated_service_token(public_platform_sdk.shield_tokens[0], "token-tenant")
    assert public_platform_sdk.shield_calls == [{"content": "bad prompt", "categories": []}]


@pytest.mark.asyncio
async def test_registered_shield_scan_projects_service_error_and_factory_tenant(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    public_platform_sdk.shield_response = {"error": "unavailable", "message": "Shield offline"}

    with pytest.raises(PlatformServiceError, match="Shield offline"):
        await registered_node("shield_scan", {})(
            platform_state(
                token=platform_token("shield:scan", tenant_id="shield-tenant"),
                final_output="text",
            ),
            {},
        )

    assert public_platform_sdk.shield_tenants == ["shield-tenant"]
    assert_attenuated_service_token(public_platform_sdk.shield_tokens[0], "shield-tenant")


@pytest.mark.asyncio
async def test_registered_worker_node_rejects_malformed_config_before_sdk(
    public_platform_sdk: PlatformSdkBoundary,
) -> None:
    with pytest.raises(PlatformServiceError, match="config validation failed"):
        await registered_node("worker_execute_code", {"timeout_seconds": 0})(
            platform_state(token=platform_token("worker:execute"), final_output="print('nope')"), {}
        )

    assert public_platform_sdk.worker_calls == []
    assert public_platform_sdk.worker_tenants == []


pytestmark = pytest.mark.ordinary
