"""Behavioral tests for service.mixins.execution.helpers.

Tests cover:
  - _resolve_tenant_id: token tenant extraction, fallback
  - build_execution_token: attenuation, sandbox identity, provenance bootstrap
  - extract_last_user_msg: dict/object messages, reversed search, fallback
  - extract_answer: message content extraction, truncation, empty
  - _redact_sensitive_keys: key suffix matching, nested dict/list
  - merge_token_usage: max() aggregation, empty/missing
  - _build_security_flags: shield mode, pii masking detection, error flag
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken, TokenBuilder

from contextunity.router.service.mixins.execution.helpers import (
    _build_security_flags,
    _redact_sensitive_keys,
    _resolve_tenant_id,
    build_execution_token,
    extract_answer,
    extract_last_user_msg,
    get_registered_project_config,
    merge_token_usage,
    resolve_dispatcher_tenant_id,
    resolve_execution_project_id,
)
from contextunity.router.service.shield_check import ShieldCheckResult

# ── _resolve_tenant_id ────────────────────────────────────────────────────


class TestResolveTenantId:
    def test_rejects_ambiguous_multi_tenant_token(self):
        token = ContextToken(token_id="t", allowed_tenants=("acme", "beta"))
        with pytest.raises(SecurityError, match="multiple allowed_tenants"):
            _resolve_tenant_id(token)

    def test_returns_only_tenant(self):
        token = ContextToken(token_id="t", allowed_tenants=("acme",))
        assert _resolve_tenant_id(token) == "acme"

    def test_raises_when_no_tenants(self):
        token = ContextToken(token_id="t", allowed_tenants=())
        with pytest.raises(SecurityError, match="no allowed_tenants"):
            _resolve_tenant_id(token)

    def test_raises_when_token_none(self):
        with pytest.raises(SecurityError, match="verified ContextToken"):
            _resolve_tenant_id(None)


# ── resolve_execution_project_id ──────────────────────────────────────────


class TestResolveExecutionProjectId:
    def test_from_resolved_registry_name(self):
        project_id = resolve_execution_project_id(
            graph_selector="analytics",
            resolved_graph_name="project:acme-proj:analytics",
        )
        assert project_id == "acme-proj"

    def test_from_project_selector(self):
        project_id = resolve_execution_project_id(
            graph_selector="project:acme-proj:analytics",
            resolved_graph_name="project:acme-proj:analytics",
        )
        assert project_id == "acme-proj"

    def test_raises_without_project_qualifier(self):
        with pytest.raises(SecurityError, match="project-qualified"):
            resolve_execution_project_id(
                graph_selector="bare_graph",
                resolved_graph_name="bare_graph",
            )


# ── resolve_dispatcher_tenant_id ──────────────────────────────────────────


class TestResolveDispatcherTenantId:
    def test_resolves_default_from_token(self):
        token = ContextToken(token_id="t", allowed_tenants=("acme",))
        assert resolve_dispatcher_tenant_id(None, token) == "acme"

    def test_rejects_unauthorized_explicit_tenant(self):
        token = ContextToken(token_id="t", allowed_tenants=("acme",))
        with pytest.raises(SecurityError, match="outside token scope"):
            resolve_dispatcher_tenant_id("explicit-org", token)

    def test_accepts_authorized_explicit_tenant(self):
        token = ContextToken(token_id="t", allowed_tenants=("acme", "beta"))
        assert resolve_dispatcher_tenant_id("beta", token) == "beta"

    def test_raises_when_default_and_token_unscoped(self):
        token = ContextToken(token_id="t", allowed_tenants=())
        with pytest.raises(SecurityError, match="no allowed_tenants"):
            resolve_dispatcher_tenant_id(None, token)


# ── get_registered_project_config ─────────────────────────────────────────


class TestGetRegisteredProjectConfig:
    def test_explicit_project_id(self):
        configs = {"proj-a": {"policy": {"mode": "strict"}}}
        result = get_registered_project_config(configs, "org-xyz", project_id="proj-a")
        assert result == {"policy": {"mode": "strict"}}

    def test_tenant_fallback_when_project_id_omitted(self):
        """Legacy callers may omit project_id; fallback lookup by tenant remains supported."""
        configs = {"acme": {"policy": {}}}
        assert get_registered_project_config(configs, "acme") == {"policy": {}}

    def test_distinct_tenant_does_not_alias_project_key(self):
        configs = {"proj-a": {"policy": {}}}
        assert get_registered_project_config(configs, "org-xyz") == {}
        assert get_registered_project_config(configs, "org-xyz", project_id="missing") == {}


# ── build_execution_token ─────────────────────────────────────────────────


class TestBuildExecutionToken:
    def test_none_token_returns_none(self):
        assert build_execution_token(None) is None

    def test_no_identity_returns_unchanged(self):
        token = ContextToken(token_id="t", user_id="u", permissions=("x",))
        result = build_execution_token(token)
        assert result.token_id == token.token_id

    def test_agent_id_sets_provenance(self):
        root = TokenBuilder().mint_root(
            user_ctx={"user_id": "user-1"},
            permissions=["tool:*"],
            ttl_s=3600,
        )
        result = build_execution_token(root, agent_id="my_graph")
        assert result.agent_id == "agent:my_graph"

    def test_platform_provenance_bootstrap(self):
        """Token without provenance gets platform origin injected."""
        token = ContextToken(token_id="t", user_id="u", permissions=("x",), provenance=())
        result = build_execution_token(token, platform="grpc")
        assert result.provenance and "grpc" in result.provenance

    def test_existing_provenance_not_overwritten(self):
        """Token WITH provenance does NOT get platform origin injected."""
        token = ContextToken(
            token_id="t",
            user_id="u",
            permissions=("x",),
            provenance=("upstream:origin",),
        )
        result = build_execution_token(token, platform="grpc", agent_id="g")
        # Original provenance preserved — platform NOT injected
        assert "upstream:origin" in result.provenance
        # grpc platform NOT in provenance (only injected when no existing provenance)
        assert "grpc" not in result.provenance


# ── extract_last_user_msg ─────────────────────────────────────────────────


class TestExtractLastUserMsg:
    def test_dict_messages(self):
        msgs = [
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "hello"},
            {"role": "assistant", "content": "hi"},
        ]
        assert extract_last_user_msg({"messages": msgs}) == "hello"

    def test_object_messages(self):
        msgs = [
            SimpleNamespace(role="user", content="first"),
            SimpleNamespace(role="user", content="last"),
        ]
        assert extract_last_user_msg({"messages": msgs}) == "last"

    def test_no_user_msg_returns_empty(self):
        msgs = [{"role": "system", "content": "init"}]
        assert extract_last_user_msg({"messages": msgs}) == ""

    def test_fallback_to_input_key(self):
        assert extract_last_user_msg({"input": "direct text"}) == "direct text"


# ── extract_answer ─────────────────────────────────────────────────────────


class TestExtractAnswer:
    def test_extracts_last_message_content(self):
        msgs = [SimpleNamespace(content="answer text")]
        assert extract_answer({"messages": msgs}) == "answer text"

    def test_truncates_long_content(self):
        msgs = [SimpleNamespace(content="x" * 10000)]
        result = extract_answer({"messages": msgs})
        assert len(result) == 5000

    def test_no_messages_returns_empty(self):
        assert extract_answer({}) == ""


# ── _redact_sensitive_keys ────────────────────────────────────────────────


class TestRedactSensitiveKeys:
    def test_redacts_signature_suffix(self):
        result = _redact_sensitive_keys({"prompt_signature": "abc123"})
        assert result["prompt_signature"] == "**REDACTED**"

    def test_preserves_normal_keys(self):
        result = _redact_sensitive_keys({"name": "test", "value": 42})
        assert result == {"name": "test", "value": 42}

    def test_handles_nested_dicts(self):
        result = _redact_sensitive_keys({"outer": {"inner_prompt": "secret", "safe": 1}})
        assert result["outer"]["inner_prompt"] == "**REDACTED**"
        assert result["outer"]["safe"] == 1

    def test_handles_lists(self):
        result = _redact_sensitive_keys([{"node_prompt": "x"}, {"name": "y"}])
        assert result[0]["node_prompt"] == "**REDACTED**"
        assert result[1]["name"] == "y"

    def test_passthrough_scalar(self):
        assert _redact_sensitive_keys("string") == "string"
        assert _redact_sensitive_keys(42) == 42


# ── merge_token_usage ─────────────────────────────────────────────────────


class TestMergeTokenUsage:
    def test_takes_max_of_both_sources(self):
        tracer = SimpleNamespace(
            get_token_usage=lambda: {"input_tokens": 100, "output_tokens": 50, "total_cost": 0.01}
        )
        state = {"_token_usage": {"input_tokens": 80, "output_tokens": 120, "total_cost": 0.02}}
        result = merge_token_usage(tracer, state)
        assert result["input_tokens"] == 100  # max(100, 80)
        assert result["output_tokens"] == 120  # max(50, 120)
        assert result["total_cost"] == 0.02  # max(0.01, 0.02)

    def test_empty_state_uses_tracer(self):
        tracer = SimpleNamespace(
            get_token_usage=lambda: {"input_tokens": 50, "output_tokens": 30, "total_cost": 0.005}
        )
        result = merge_token_usage(tracer, {})
        assert result["input_tokens"] == 50
        assert result["output_tokens"] == 30


# ── _build_security_flags ─────────────────────────────────────────────────


class TestBuildSecurityFlags:
    def test_shield_enabled_when_mode_is_shield(self):
        guard = ShieldCheckResult(blocked=False, reason="", mode="shield")
        flags = _build_security_flags(guard, [], "")
        assert flags["shield_enabled"] is True
        assert flags["shield_mode"] == "shield"

    def test_shield_disabled_when_passthrough(self):
        guard = ShieldCheckResult(blocked=False, reason="", mode="passthrough")
        flags = _build_security_flags(guard, [], "")
        assert flags["shield_enabled"] is False

    def test_pii_masking_enabled_when_provenance_has_pii(self):
        flags = _build_security_flags(None, ["node:planner", "pii:applied"], "")
        assert flags["pii_masking_enabled"] is True

    def test_pii_masking_enabled_when_provenance_has_privacy_pii_applied(self):
        flags = _build_security_flags(None, ["node:planner", "privacy:pii_applied"], "")
        assert flags["pii_masking_enabled"] is True

    def test_pii_masking_disabled_without_pii_provenance(self):
        flags = _build_security_flags(None, ["node:planner"], "")
        assert flags["pii_masking_enabled"] is False

    def test_error_flag_set(self):
        flags = _build_security_flags(None, [], "graph crashed")
        assert flags["error"] == "graph crashed"

    def test_none_guard_result_no_shield_keys(self):
        flags = _build_security_flags(None, [], "")
        assert "shield_enabled" not in flags
