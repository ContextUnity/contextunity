"""Tenant-attenuation audit-trail tests for secure nodes."""

import pytest

from contextunity.router.core.context import get_accumulated_provenance
from contextunity.router.cortex.secure_node import make_secure_node

from .secure_node_test_support import (
    _attenuation_entries,
    _set_multi_tenant_token,
    _set_token,
    _sync_node,
    _tenant_scope_default,
    multi_tenant_root_token,
    root_token,
)

__all__ = [
    "_set_multi_tenant_token",
    "_set_token",
    "_tenant_scope_default",
    "multi_tenant_root_token",
    "root_token",
]

# ── 14. Tenant Attenuation Audit Trail (v1alpha7 Phase E3) ────────────────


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
