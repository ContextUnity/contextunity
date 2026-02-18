"""Contract tests: Token is SPOT for user_id and tenant_id.

Guarantees:
  1. ExecuteAgentPayload and ExecuteDispatcherPayload have NO tenant_id field.
  2. _resolve_tenant_id always derives tenant from token.allowed_tenants[0].
  3. validate_dispatcher_access has NO tenant_id parameter.
  4. ContextToken.user_id is carried through metadata injection (not payload).
  5. Payload with tenant_id is silently ignored (Pydantic extra=ignore).
"""

from __future__ import annotations

import inspect
from unittest.mock import MagicMock

# ============================================================================
# 1. Payload Models — tenant_id MUST NOT exist as a field
# ============================================================================


class TestPayloadNoTenantField:
    """Payloads must NOT contain tenant_id. Token is SPOT."""

    def test_execute_agent_payload_has_no_tenant_id(self):
        from contextrouter.service.payloads import ExecuteAgentPayload

        field_names = set(ExecuteAgentPayload.model_fields.keys())
        assert "tenant_id" not in field_names, (
            "ExecuteAgentPayload must not have tenant_id — Token is SPOT"
        )

    def test_execute_dispatcher_payload_has_no_tenant_id(self):
        from contextrouter.service.payloads import ExecuteDispatcherPayload

        field_names = set(ExecuteDispatcherPayload.model_fields.keys())
        assert "tenant_id" not in field_names, (
            "ExecuteDispatcherPayload must not have tenant_id — Token is SPOT"
        )

    def test_execute_agent_payload_accepts_without_tenant(self):
        """Payload must be valid WITHOUT tenant_id."""
        from contextrouter.service.payloads import ExecuteAgentPayload

        payload = ExecuteAgentPayload(
            agent_id="test_graph",
            input={"messages": [{"role": "user", "content": "hello"}]},
        )
        assert payload.agent_id == "test_graph"
        assert not hasattr(payload, "tenant_id") or "tenant_id" not in payload.model_fields

    def test_execute_dispatcher_payload_accepts_without_tenant(self):
        """Payload must be valid WITHOUT tenant_id."""
        from contextrouter.service.payloads import ExecuteDispatcherPayload

        payload = ExecuteDispatcherPayload(
            messages=[{"role": "user", "content": "hello"}],
        )
        assert len(payload.messages) == 1

    def test_payload_ignores_extra_tenant_id(self):
        """If caller still sends tenant_id, it should be silently ignored."""
        from contextrouter.service.payloads import ExecuteAgentPayload

        # This should not raise — extra fields are dropped
        payload = ExecuteAgentPayload(
            agent_id="test",
            input={"messages": []},
            tenant_id="should_be_ignored",  # legacy caller
        )
        assert not hasattr(payload, "tenant_id") or "tenant_id" not in payload.model_fields


# ============================================================================
# 2. _resolve_tenant_id — always from token, never from payload
# ============================================================================


class TestResolveTenantId:
    """_resolve_tenant_id must derive tenant from token.allowed_tenants[0]."""

    def test_single_tenant_token(self):
        from contextrouter.service.mixins.execution import _resolve_tenant_id

        token = MagicMock()
        token.allowed_tenants = ("med2lik",)
        assert _resolve_tenant_id(token) == "med2lik"

    def test_multi_tenant_token_takes_first(self):
        from contextrouter.service.mixins.execution import _resolve_tenant_id

        token = MagicMock()
        token.allowed_tenants = ("clinic_kyiv", "clinic_lviv")
        assert _resolve_tenant_id(token) == "clinic_kyiv"

    def test_empty_tenants_returns_default(self):
        from contextrouter.service.mixins.execution import _resolve_tenant_id

        token = MagicMock()
        token.allowed_tenants = ()
        assert _resolve_tenant_id(token) == "default"

    def test_none_token_returns_default(self):
        from contextrouter.service.mixins.execution import _resolve_tenant_id

        assert _resolve_tenant_id(None) == "default"

    def test_function_signature_has_no_params_argument(self):
        """_resolve_tenant_id must accept ONLY token — no payload/params."""
        from contextrouter.service.mixins.execution import _resolve_tenant_id

        sig = inspect.signature(_resolve_tenant_id)
        param_names = list(sig.parameters.keys())
        assert param_names == ["token"], (
            f"_resolve_tenant_id must accept only 'token', got {param_names}"
        )


# ============================================================================
# 3. validate_dispatcher_access — no tenant_id parameter
# ============================================================================


class TestValidateDispatcherAccessSignature:
    """validate_dispatcher_access must NOT accept tenant_id."""

    def test_no_tenant_id_parameter(self):
        from contextrouter.service.security import validate_dispatcher_access

        sig = inspect.signature(validate_dispatcher_access)
        param_names = set(sig.parameters.keys())
        assert "tenant_id" not in param_names, (
            "validate_dispatcher_access must not accept tenant_id — "
            "tenant is derived from token, cross-validation is a tautology"
        )

    def test_accepts_unit_and_context(self):
        from contextrouter.service.security import validate_dispatcher_access

        sig = inspect.signature(validate_dispatcher_access)
        param_names = list(sig.parameters.keys())
        assert "unit" in param_names
        assert "context" in param_names


# ============================================================================
# 4. ContextToken — user_id and allowed_tenants fields exist
# ============================================================================


class TestContextTokenFields:
    """ContextToken must have user_id and allowed_tenants as canonical fields."""

    def test_token_has_user_id_field(self):
        from contextcore.tokens import ContextToken

        token = ContextToken(token_id="test")
        assert hasattr(token, "user_id")
        # Default is None
        assert token.user_id is None

    def test_token_has_allowed_tenants_field(self):
        from contextcore.tokens import ContextToken

        token = ContextToken(token_id="test", allowed_tenants=("t1",))
        assert token.allowed_tenants == ("t1",)

    def test_token_user_id_is_set_correctly(self):
        from contextcore.tokens import ContextToken

        token = ContextToken(token_id="test", user_id="user@example.com")
        assert token.user_id == "user@example.com"

    def test_can_access_tenant_validates_correctly(self):
        from contextcore.tokens import ContextToken

        token = ContextToken(
            token_id="test",
            allowed_tenants=("med2lik",),
        )
        assert token.can_access_tenant("med2lik") is True
        assert token.can_access_tenant("other") is False

    def test_admin_token_accesses_all_tenants(self):
        """Empty allowed_tenants = admin token, can access anything."""
        from contextcore.tokens import ContextToken

        token = ContextToken(token_id="admin", allowed_tenants=())
        assert token.can_access_tenant("any_tenant") is True


# ============================================================================
# 5. Token SPOT Integration — end-to-end contract
# ============================================================================


class TestTokenSPOTContract:
    """Token is the Single Point of Truth for identity.

    user_id, tenant_id — ONLY from token.
    Payload carries ONLY execution context (agent_id, input, config, platform).
    """

    def test_execute_agent_payload_required_fields_are_minimal(self):
        """Only agent_id and input are required. No identity fields."""
        from contextrouter.service.payloads import ExecuteAgentPayload

        required = {
            name for name, field in ExecuteAgentPayload.model_fields.items() if field.is_required()
        }
        assert required == {"agent_id", "input"}, (
            f"ExecuteAgentPayload required fields should be only agent_id+input, got {required}"
        )

    def test_execute_dispatcher_payload_required_fields(self):
        """Only messages is required. No identity fields."""
        from contextrouter.service.payloads import ExecuteDispatcherPayload

        required = {
            name
            for name, field in ExecuteDispatcherPayload.model_fields.items()
            if field.is_required()
        }
        assert required == {"messages"}, (
            f"ExecuteDispatcherPayload required fields should be only messages, got {required}"
        )

    def test_identity_fields_not_in_any_payload(self):
        """No payload should contain user_id or tenant_id as model fields."""
        from contextrouter.service.payloads import (
            ExecuteAgentPayload,
            ExecuteDispatcherPayload,
        )

        identity_fields = {"user_id", "tenant_id", "allowed_tenants", "permissions"}

        for model in (ExecuteAgentPayload, ExecuteDispatcherPayload):
            field_names = set(model.model_fields.keys())
            leaked = identity_fields & field_names
            assert not leaked, (
                f"{model.__name__} leaks identity fields: {leaked}. "
                "Identity must come from ContextToken only."
            )
