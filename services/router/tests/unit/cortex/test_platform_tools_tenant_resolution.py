"""Tests for platform_tools.helpers.base tenant resolution (v1alpha7 Phase E4 / OQ #2).

``resolve_tenant_from_state`` is the single choke point every platform tool
(Brain, Shield, worker, reflect, sql_visualizer) uses to derive the execution
tenant from the node-scoped ``ContextToken``. It must never silently pick
``allowed_tenants[0]`` for a genuinely multi-tenant token — that made data-memory
reads/writes order-dependent rather than explicit.
"""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.compiler.platform_tools.helpers.base import (
    resolve_tenant_and_token,
    resolve_tenant_from_state,
)
from contextunity.router.cortex.types import require_graph_state


def _token(allowed_tenants: tuple[str, ...]) -> ContextToken:
    return ContextToken(token_id="test-token", allowed_tenants=allowed_tenants)


def test_single_tenant_token_resolves_unambiguously():
    """Single-tenant behavior is unchanged — the common case today."""
    state = require_graph_state({"__token__": _token(("tenant-a",))})
    assert resolve_tenant_from_state(state, binding="brain_search") == "tenant-a"


def test_missing_token_fails_closed():
    with pytest.raises(SecurityError, match="requires a valid"):
        resolve_tenant_from_state(require_graph_state({}), binding="brain_search")


def test_empty_allowed_tenants_fails_closed():
    state = require_graph_state({"__token__": _token(())})
    with pytest.raises(SecurityError, match="no allowed_tenants"):
        resolve_tenant_from_state(state, binding="brain_search")


def test_multi_tenant_token_fails_closed_instead_of_picking_first():
    """The regression this fix targets: a multi-tenant token must not
    silently resolve to allowed_tenants[0] by list order."""
    state = require_graph_state({"__token__": _token(("tenant-b", "tenant-a"))})
    with pytest.raises(SecurityError, match="multiple allowed_tenants"):
        resolve_tenant_from_state(state, binding="brain_search")


def test_multi_tenant_rejection_is_order_independent():
    """Reordering allowed_tenants must not change the outcome — there is no
    'first' tenant to silently prefer."""
    state_a = require_graph_state({"__token__": _token(("tenant-a", "tenant-b"))})
    state_b = require_graph_state({"__token__": _token(("tenant-b", "tenant-a"))})
    with pytest.raises(SecurityError):
        resolve_tenant_from_state(state_a, binding="brain_search")
    with pytest.raises(SecurityError):
        resolve_tenant_from_state(state_b, binding="brain_search")


def test_resolve_tenant_and_token_single_tenant():
    token = _token(("tenant-a",))
    state = require_graph_state({"__token__": token})
    tenant_id, resolved_token = resolve_tenant_and_token(state, binding="brain_memory_read")
    assert tenant_id == "tenant-a"
    assert resolved_token is token


def test_resolve_tenant_and_token_multi_tenant_fails_closed():
    state = require_graph_state({"__token__": _token(("tenant-a", "tenant-b"))})
    with pytest.raises(SecurityError, match="multiple allowed_tenants"):
        resolve_tenant_and_token(state, binding="brain_memory_write")


pytestmark = pytest.mark.ordinary
