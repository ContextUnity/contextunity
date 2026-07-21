"""Capability, scope, provenance, and sync/async secure-node behavior."""

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken

from contextunity.router.core.context import get_accumulated_provenance
from contextunity.router.cortex.secure_node import make_secure_node

from .secure_node_test_support import (
    _async_node,
    _set_token,
    _sync_node,
    _tenant_scope_default,
    root_token,
)

__all__ = ["_set_token", "_tenant_scope_default", "root_token"]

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
