"""Behavioral tests for secure_node.make_secure_node.

Tests cover:
  - SecurityError on missing token (fail-closed)
  - Token injection into state (__token__ key)
  - Capability stripping (attenuated permissions)
  - Pass-through mode (infrastructure nodes)
  - PII masking scope resolution
  - Provenance recording (node + shield)
  - Sync/async node parity
  - Service scope injection
  - Execute tools scope injection
"""

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import SecurityError, TamperDetectedError
from contextunity.core.tokens import ContextToken, TokenBuilder

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.context import (
    get_accumulated_provenance,
    get_current_access_token,
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.secure_node import make_secure_node

# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture
def root_token():
    """Broad-permission root token for testing capability stripping."""
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=[
            "router:execute",
            "shield:secrets:read",
            "shield:secrets:read:default/api_keys/planner/model_secret_ref",
            "brain:search",
            "tool:medical_sql",
            "tool:medical_sql:execute",
            "privacy:anonymize",
            "privacy:deanonymize",
            "privacy:check_pii",
        ],
        ttl_s=3600,
        allowed_tenants=["default"],
    )


@pytest.fixture
def _set_token(root_token):
    """Context manager that sets and cleans up token + provenance."""
    token_ref = set_current_access_token(root_token)
    accum_ref = init_provenance_accumulator()
    yield root_token
    reset_provenance_accumulator(accum_ref)
    reset_current_access_token(token_ref)


@pytest.fixture(autouse=True)
def _tenant_scope_default(monkeypatch):
    """Secure-node unit tests focus on capability stripping, not tenant resolution."""
    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        lambda *args, **kwargs: ("default",),
    )


@pytest.fixture
def _enable_post_node_recording(tmp_path):
    config = RouterConfig()
    config.memory.synapse_post_node_recording_enabled = True
    config.memory.dlq0_path = str(tmp_path / "router-dlq0.jsonl")
    set_core_config(config)
    yield
    reset_core_config()


def _sync_node(state: dict, config: dict) -> dict:
    """Captures the injected __token__ for assertion."""
    return {"result": "ok", "__captured_token__": state.get("__token__")}


async def _async_node(state: dict, config: dict) -> dict:
    return {"result": "async_ok", "__captured_token__": state.get("__token__")}


# ── 1. Fail-Closed: SecurityError Without Token ──────────────────────────


@pytest.mark.asyncio
async def test_no_token_raises_security_error():
    """Node execution without an active ContextToken raises SecurityError."""
    secure = make_secure_node("blocked_node", _sync_node, requires_llm=False)
    # No token set — fail-closed
    with pytest.raises(SecurityError):
        await secure({"state": "init"}, {})


# ── 2. Token Injection Into State ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_token_injected_into_state(_set_token):
    """Wrapped node receives an attenuated __token__ in its state dict."""
    secure = make_secure_node("injector", _sync_node, requires_llm=False)

    result = await secure({"state": "init"}, {})

    captured = result.get("__captured_token__")
    assert captured is not None, "Node must receive __token__ in state"
    assert isinstance(captured, ContextToken)


# ── 3. Capability Stripping ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_capability_stripping_narrows_permissions(_set_token):
    """Attenuated token has ONLY the scopes the node needs, not the full root set."""
    secure = make_secure_node(
        "narrow_node",
        _sync_node,
        requires_llm=False,
        service_scopes=["brain:search"],
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("brain:search"), "Granted scope must be present"
    # Root had router:execute but the node didn't request it — must be stripped
    assert not captured.has_permission("router:execute"), (
        "Permissions not requested by node must be stripped"
    )


@pytest.mark.asyncio
async def test_llm_node_gets_shield_scopes(_set_token):
    """Node with requires_llm=True and model_secret_ref gets shield:secrets:read scopes."""
    secure = make_secure_node(
        "planner",
        _sync_node,
        {"model_secret_ref": "openai-key"},
        requires_llm=True,
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("shield:secrets:read")


# ── 4. Pass-Through Mode ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_pass_through_preserves_full_token(_set_token, root_token):
    """pass_through_token=True skips attenuation — full root token passes through."""
    secure = make_secure_node(
        "infra_node",
        _sync_node,
        {"pii_masking": False},
        requires_llm=False,
        pass_through_token=True,
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    # Must be the original root token, not attenuated
    assert captured.token_id == root_token.token_id
    assert captured.has_permission("router:execute"), "Pass-through must preserve all permissions"
    assert captured.has_permission("brain:search"), "Pass-through must preserve all permissions"


# ── 5. PII Masking Scope Resolution ──────────────────────────────────────


@pytest.mark.asyncio
async def test_pii_masking_adds_zero_scopes(_set_token):
    """Node with pii_masking=True gets privacy:anonymize, privacy:deanonymize, privacy:check_pii."""
    from unittest.mock import patch

    secure = make_secure_node(
        "pii_node",
        _sync_node,
        {"pii_masking": True},
        requires_llm=False,
    )

    # Mock PII session — we only need to verify token scopes, not run real pipeline
    with (
        patch("contextunity.router.cortex.secure_node.dispatch_custom_event"),
        patch("contextunity.router.cortex.utils.pii.PiiSession._create_anonymizer"),
    ):
        result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("privacy:anonymize")
    assert captured.has_permission("privacy:deanonymize")
    assert captured.has_permission("privacy:check_pii")


@pytest.mark.asyncio
async def test_no_pii_no_privacy_scopes(_set_token):
    """Node with explicit pii_masking=False does NOT get privacy:* scopes."""
    secure = make_secure_node(
        "clean_node",
        _sync_node,
        {"pii_masking": False},
        requires_llm=False,
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert not captured.has_permission("privacy:anonymize")


# ── 6. Provenance Recording ──────────────────────────────────────────────


@pytest.mark.asyncio
async def test_provenance_records_node_name(_set_token):
    """Provenance accumulator records 'node:{name}' for every execution."""
    secure = make_secure_node("prov_node", _sync_node, requires_llm=False)

    await secure({"state": "init"}, {})

    history = get_accumulated_provenance()
    assert "node:prov_node" in history


@pytest.mark.asyncio
async def test_provenance_records_shield_when_enabled(_set_token):
    """Shield secrets paths are recorded when shield is enabled in project config."""
    secure = make_secure_node(
        "planner",
        _sync_node,
        {"model_secret_ref": "openai-key"},
        requires_llm=True,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {"services": {"shield": {"enabled": True}}}},
    }
    await secure(state, {})

    history = get_accumulated_provenance()
    assert "node:planner" in history
    shield_entries = [h for h in history if h.startswith("shield:secrets:read:")]
    assert len(shield_entries) >= 1, "Shield secret fetch must be in provenance"


@pytest.mark.asyncio
async def test_provenance_no_shield_when_disabled(_set_token):
    """Shield secrets paths are NOT recorded when shield is disabled."""
    secure = make_secure_node(
        "planner",
        _sync_node,
        {"model_secret_ref": "openai-key"},
        requires_llm=True,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {"services": {"shield": {"enabled": False}}}},
    }
    await secure(state, {})

    history = get_accumulated_provenance()
    shield_entries = [h for h in history if h.startswith("shield:secrets:read:")]
    assert len(shield_entries) == 0, "Shield provenance must not appear when disabled"


# ── 7. Sync/Async Parity ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_sync_node_returns_result(_set_token):
    """Synchronous node function wrapped in secure_node returns correct result."""
    secure = make_secure_node("sync_test", _sync_node, requires_llm=False)
    result = await secure({"state": "init"}, {})
    assert result["result"] == "ok"


@pytest.mark.asyncio
async def test_async_node_returns_result(_set_token):
    """Async node function wrapped in secure_node returns correct result."""
    secure = make_secure_node("async_test", _async_node, requires_llm=False)
    result = await secure({"state": "init"}, {})
    assert result["result"] == "async_ok"


# ── 8. Execute Tools Scope Injection ──────────────────────────────────────


@pytest.mark.asyncio
async def test_execute_tools_grants_tool_scopes(_set_token):
    """execute_tools=['medical_sql'] adds tool:medical_sql:execute + bare tool:medical_sql."""
    secure = make_secure_node(
        "tool_node",
        _sync_node,
        requires_llm=False,
        execute_tools=["medical_sql"],
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("tool:medical_sql:execute")
    assert captured.has_permission("tool:medical_sql")


# ── 9. Service Scopes Injection ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_service_scopes_added_to_token(_set_token):
    """service_scopes are added to the attenuated token."""
    secure = make_secure_node(
        "svc_node",
        _sync_node,
        requires_llm=False,
        service_scopes=["brain:search"],
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("brain:search")


# ── 10. Token Restored After Execution ────────────────────────────────────


@pytest.mark.asyncio
async def test_token_restored_after_execution(_set_token, root_token):
    """After node execution, the original root token is restored in context."""
    secure = make_secure_node("restore_test", _sync_node, requires_llm=False)

    await secure({"state": "init"}, {})

    # After execution, current token must be the root again
    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_token_restored_even_on_error(_set_token, root_token):
    """Token is restored even when the inner node raises an exception."""

    def _failing_node(state, config):
        raise RuntimeError("boom")

    secure = make_secure_node("crash_test", _failing_node, requires_llm=False)

    with pytest.raises(RuntimeError):
        await secure({"state": "init"}, {})

    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_post_node_recording_captures_success(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    recorded: list[tuple[NodeExecutionObservation, ContextToken]] = []

    async def _capture(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        recorded.append((observation, access_token))

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _capture,
    )
    secure = make_secure_node(
        "worker_node",
        _sync_node,
        {"config": {"node_role": "worker"}},
        requires_llm=False,
    )

    result = await secure(
        {
            "tenant_id": "default",
            "trace_id": "run-1",
            "metadata": {"agent_id": "agent-1", "graph_name": "support_graph"},
        },
        {},
    )

    assert result["result"] == "ok"
    observation, token = recorded[0]
    assert token.allowed_tenants == ("default",)
    assert observation["tenant_id"] == "default"
    assert observation["agent_id"] == "agent-1"
    assert observation["graph_name"] == "support_graph"
    assert observation["graph_run_id"] == "run-1"
    assert observation["node_name"] == "worker_node"
    assert observation["node_role"] == "worker"
    assert observation["action_type"] == "node_execution"
    assert observation["action_data"]["success"] is True
    assert observation["fault_class"] is None
    assert observation["metadata"]["source"] == "router.secure_node"


@pytest.mark.asyncio
async def test_post_node_recording_captures_failure_without_masking_exception(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    recorded: list[NodeExecutionObservation] = []

    def _failing_node(state: dict, config: dict) -> dict:
        raise ValueError("bad tool output")

    async def _capture(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        recorded.append(observation)

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _capture,
    )
    secure = make_secure_node("worker_node", _failing_node, requires_llm=False)

    with pytest.raises(ValueError, match="bad tool output"):
        await secure({"tenant_id": "default", "metadata": {}}, {})

    observation = recorded[0]
    assert observation["action_data"]["success"] is False
    assert observation["action_data"]["error_type"] == "ValueError"
    assert observation["fault_class"] == "agent_fault"


@pytest.mark.asyncio
async def test_post_node_recording_failure_does_not_mask_node_result(
    _set_token,
    _enable_post_node_recording,
    monkeypatch,
):
    async def _broken_recorder(
        observation: NodeExecutionObservation,
        *,
        access_token: ContextToken,
    ) -> None:
        raise RuntimeError("brain unavailable")

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.record_node_execution_observation",
        _broken_recorder,
    )
    secure = make_secure_node("worker_node", _sync_node, requires_llm=False)

    result = await secure({"tenant_id": "default", "metadata": {}}, {})

    assert result["result"] == "ok"


# ── 11. Default Parameter Mutation Killers ────────────────────────────────


@pytest.mark.asyncio
async def test_default_requires_llm_grants_shield_scopes(_set_token):
    """Default requires_llm=True (no explicit kwarg) grants shield:secrets:read when secret_ref is provided.

    Kills mutant: requires_llm: bool = True → False.
    """
    secure = make_secure_node(
        "default_llm_node",
        _sync_node,
        {"model_secret_ref": "some-key"},
        # NOTE: requires_llm NOT passed — uses default True
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("shield:secrets:read"), (
        "Default requires_llm=True must grant shield scopes when model_secret_ref is set"
    )


@pytest.mark.asyncio
async def test_default_pass_through_false_does_attenuation(_set_token, root_token):
    """Default pass_through_token=False (no explicit kwarg) does capability stripping.

    Kills mutant: pass_through_token: bool = False → True.
    """
    secure = make_secure_node(
        "stripped_node",
        _sync_node,
        requires_llm=False,
        service_scopes=["brain:search"],
        # NOTE: pass_through_token NOT passed — uses default False
    )

    result = await secure({"state": "init"}, {})

    captured: ContextToken = result["__captured_token__"]
    # Attenuated token should have ONLY brain:search, not the full root set
    assert captured.has_permission("brain:search")
    assert not captured.has_permission("router:execute"), (
        "Default pass_through=False must strip permissions not requested by node"
    )


# ── 12. Provenance Flag Inversion ─────────────────────────────────────────


@pytest.mark.asyncio
async def test_provenance_privacy_pii_applied(_set_token):
    """privacy:pii_applied provenance recorded when PII masking is active.

    PII masking is always-on by default in Router privacy.
    """
    from unittest.mock import patch

    secure = make_secure_node(
        "pii_prov_node",
        _sync_node,
        {"pii_masking": True},
        requires_llm=False,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {}},
    }

    with (
        patch("contextunity.router.cortex.secure_node.dispatch_custom_event"),
        patch("contextunity.router.cortex.utils.pii.PiiSession._create_anonymizer"),
    ):
        await secure(state, {})

    history = get_accumulated_provenance()
    assert "privacy:pii_applied" in history, (
        "PII provenance must always be recorded when pii_masking=True"
    )


@pytest.mark.asyncio
async def test_provenance_no_pii_when_explicitly_disabled(_set_token):
    """privacy:pii_applied NOT recorded when pii_masking explicitly False."""
    secure = make_secure_node(
        "no_pii_prov",
        _sync_node,
        {"pii_masking": False},
        requires_llm=False,
    )

    state = {
        "state": "init",
        "metadata": {"project_config": {}},
    }

    await secure(state, {})

    history = get_accumulated_provenance()
    assert "privacy:pii_applied" not in history, (
        "PII provenance must NOT appear when pii_masking is explicitly disabled"
    )


# ── 13. Prompt Integrity Key Material ─────────────────────────────────────


@pytest.mark.asyncio
async def test_prompt_integrity_without_project_secret_fails_closed(_set_token, monkeypatch):
    """Signed prompt must fail closed when CU_PROJECT_SECRET is unavailable."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="")),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [
                    {
                        "name": "planner",
                        "prompt_signature": "test-project:hmac-001.payload.signature",
                    }
                ],
                "graph": {
                    "default": {
                        "config": {"planner_prompt": "Use verified prompt only."},
                        "nodes": [],
                    }
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="CU_PROJECT_SECRET"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_uses_cu_project_secret(_set_token, monkeypatch):
    """Runtime prompt verification uses the same CU_PROJECT_SECRET as SDK signing."""
    from contextunity.core.sdk.prompt_integrity import sign_prompt
    from contextunity.core.signing import HmacBackend

    prompt = "Use verified prompt only."
    signature = sign_prompt(prompt, HmacBackend("test-project", "s3cr3t"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="s3cr3t")),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [{"name": "planner", "prompt_signature": signature}],
                "graph": {"default": {"config": {"planner_prompt": prompt}, "nodes": []}},
            }
        },
    }

    await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_stripped_signature_fails_closed(_set_token, monkeypatch):
    """A node that ships an LLM prompt but no signature is treated as tampering.

    Regression for WS-9: an attacker must not be able to bypass prompt-integrity
    verification simply by removing ``prompt_signature`` from the manifest while
    keeping (or injecting) the prompt text.
    """
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="s3cr3t")),
    )
    # Open-source mode: no Shield → HMAC verification path.
    monkeypatch.setattr("contextunity.router.service.shield_client.get_shield_url", lambda: "")

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                # Node carries NO prompt_signature …
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {
                        # … but a prompt is present (possibly injected).
                        "config": {"planner_prompt": "Injected unsigned prompt."},
                        "nodes": [],
                    }
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="no integrity signature"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_shield_enabled_skips_local_hmac(_set_token, monkeypatch):
    """Shield-enabled projects do not need router-local prompt signatures."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="")),
    )
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_verify_secret",
        lambda *a, **k: pytest.fail("secure_node must not compare prompts via Shield"),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": True}},
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {"config": {"planner_prompt": "Use Shield prompt."}, "nodes": []}
                },
            }
        },
    }

    await secure(state, {})


@pytest.mark.asyncio
async def test_shield_prompt_ref_gets_project_node_identity(_set_token, monkeypatch):
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="")),
    )

    secure = make_secure_node(
        "planner",
        _sync_node,
        {"name": "planner", "type": "llm", "prompt_ref": "src/prompts.py::PLANNER"},
        requires_llm=True,
    )
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": True}},
                "policy": {"models": {"llm": {"default": "openai/gpt-5-mini"}}},
                "nodes": [
                    {
                        "name": "planner",
                        "type": "llm",
                        "prompt_ref": "src/prompts.py::PLANNER",
                    }
                ],
                "graph": {"default": {"config": {}, "nodes": []}},
            }
        },
    }

    result = await secure(state, {})

    captured: ContextToken = result["__captured_token__"]
    assert captured.has_permission("shield:secrets:read")
    assert captured.agent_id == "node:test-project:planner"


@pytest.mark.asyncio
async def test_prompt_integrity_shield_url_does_not_select_shield_mode(_set_token, monkeypatch):
    """A global Shield URL must not bypass OSS HMAC checks for this project."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="")),
    )
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.get_shield_url", lambda: "shield:50054"
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "services": {"shield": {"enabled": False}},
                "nodes": [{"name": "planner"}],
                "graph": {
                    "default": {"config": {"planner_prompt": "Unsigned prompt."}, "nodes": []}
                },
            }
        },
    }

    with pytest.raises(TamperDetectedError, match="no integrity signature|CU_PROJECT_SECRET"):
        await secure(state, {})


@pytest.mark.asyncio
async def test_prompt_integrity_no_prompt_is_skipped(_set_token, monkeypatch):
    """A node without any LLM prompt has nothing to verify and must not raise."""
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: SimpleNamespace(security=SimpleNamespace(project_secret="")),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)
    state = {
        "state": "init",
        "metadata": {
            "project_config": {
                "project_id": "test-project",
                "allowed_tenants": ["default"],
                "nodes": [{"name": "planner"}],
                "graph": {"default": {"config": {}, "nodes": []}},
            }
        },
    }

    # No prompt → no signature required → no TamperDetectedError.
    await secure(state, {})


# ── 14. Tenant Attenuation Audit Trail (v1alpha7 Phase E3) ────────────────


@pytest.fixture
def multi_tenant_root_token():
    """Root token spanning three tenants — enough to exercise graph- and
    node-level narrowing as two distinct, monotonically decreasing steps."""
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=[
            "router:execute",
            "privacy:anonymize",
            "privacy:deanonymize",
            "privacy:check_pii",
        ],
        ttl_s=3600,
        allowed_tenants=["tenant-a", "tenant-b", "tenant-c"],
    )


@pytest.fixture
def _set_multi_tenant_token(multi_tenant_root_token):
    token_ref = set_current_access_token(multi_tenant_root_token)
    accum_ref = init_provenance_accumulator()
    yield multi_tenant_root_token
    reset_provenance_accumulator(accum_ref)
    reset_current_access_token(token_ref)


def _attenuation_entries(history: list[str]) -> list[str]:
    return [h for h in history if h.startswith("attenuation:")]


@pytest.mark.asyncio
async def test_no_narrowing_records_no_attenuation_event(_set_token):
    """When effective tenants equal the token's own scope, no audit event is emitted."""
    secure = make_secure_node("same_scope_node", _sync_node, requires_llm=False)
    await secure({"state": "init"}, {})

    assert _attenuation_entries(get_accumulated_provenance()) == []


@pytest.mark.asyncio
async def test_graph_level_narrowing_records_attenuation_event(
    _set_multi_tenant_token, monkeypatch
):
    """A graph-level tenant override narrower than the token's scope is recorded."""
    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        lambda *a, **k: ("tenant-a", "tenant-b"),
    )
    secure = make_secure_node("graph_node", _sync_node, requires_llm=False)
    await secure({"state": "init"}, {})

    entries = _attenuation_entries(get_accumulated_provenance())
    assert len(entries) == 1
    assert entries[0].startswith("attenuation:graph_node:")
    assert "parent=tenant-a,tenant-b,tenant-c" in entries[0]
    assert "child=tenant-a,tenant-b" in entries[0]


@pytest.mark.asyncio
async def test_sequential_graph_and_node_narrowing_is_monotonic(
    _set_multi_tenant_token, monkeypatch
):
    """Two nodes in the same execution, narrowing further at each step, must
    produce a monotonically narrowing (non-increasing, subset-ordered) chain
    of child scopes in provenance order — the audit trail conformance case
    for v1alpha7 Phase E3."""
    tenants_by_node = {
        "graph_node": ("tenant-a", "tenant-b"),
        "leaf_node": ("tenant-a",),
    }
    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        lambda state, node_name, **k: tenants_by_node[node_name],
    )

    graph_secure = make_secure_node("graph_node", _sync_node, requires_llm=False)
    leaf_secure = make_secure_node("leaf_node", _sync_node, requires_llm=False)

    await graph_secure({"state": "init"}, {})
    await leaf_secure({"state": "init"}, {})

    entries = _attenuation_entries(get_accumulated_provenance())
    assert len(entries) == 2

    def _child_scope(entry: str) -> set[str]:
        child_part = entry.split(":child=")[1].split(":token=")[0]
        return set(child_part.split(","))

    child_scopes = [_child_scope(e) for e in entries]
    # Monotonically narrowing: each subsequent child scope is a subset of the previous.
    for earlier, later in zip(child_scopes, child_scopes[1:]):
        assert later <= earlier, f"Scope chain must narrow, got {earlier} -> {later}"
    assert child_scopes[0] == {"tenant-a", "tenant-b"}
    assert child_scopes[1] == {"tenant-a"}


@pytest.mark.asyncio
async def test_pass_through_records_no_attenuation_event(_set_multi_tenant_token, monkeypatch):
    """pass_through_token=True bypasses attenuation entirely — no audit event."""
    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        lambda *a, **k: ("tenant-a",),
    )
    secure = make_secure_node("infra_node", _sync_node, requires_llm=False, pass_through_token=True)
    await secure({"state": "init"}, {})

    assert _attenuation_entries(get_accumulated_provenance()) == []
