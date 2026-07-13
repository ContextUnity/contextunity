"""Worker-wide tenant parsing and reserved-tenant policy checks."""

from contextunity.worker.core.tenant_gate import (
    is_reserved_worker_tenant,
    ordered_worker_tenants,
    worker_tenants,
)


def test_worker_tenant_parser_preserves_order_and_removes_duplicates() -> None:
    raw = " acme, _doc,acme,, beta "

    assert ordered_worker_tenants(raw) == ["acme", "_doc", "beta"]
    assert worker_tenants(raw) == {"acme", "_doc", "beta"}


def test_reserved_policy_only_allows_documentation_when_requested() -> None:
    assert is_reserved_worker_tenant("acme", allow_documentation=False) is False
    assert is_reserved_worker_tenant("_doc", allow_documentation=False) is True
    assert is_reserved_worker_tenant("_doc", allow_documentation=True) is False
    assert is_reserved_worker_tenant("_test", allow_documentation=True) is True
    assert is_reserved_worker_tenant("_system", allow_documentation=True) is True
    assert is_reserved_worker_tenant("_future", allow_documentation=True) is True
