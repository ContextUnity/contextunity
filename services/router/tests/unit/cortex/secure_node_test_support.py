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

import pytest
from contextunity.core.tokens import TokenBuilder

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.context import (
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)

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
