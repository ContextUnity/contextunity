"""Worker Router permission-profile contract."""

from __future__ import annotations

from contextunity.core.permissions import (
    Permissions,
    brain_caller_permissions,
    service_session_permissions,
)


def test_worker_router_authority_has_execute_but_not_direct_node_permission() -> None:
    worker_session_permissions = service_session_permissions("worker")
    worker_token_permissions = brain_caller_permissions("worker")

    assert Permissions.ROUTER_EXECUTE in worker_session_permissions
    assert Permissions.ROUTER_EXECUTE in worker_token_permissions
    assert Permissions.ROUTER_EXECUTE_NODE not in worker_session_permissions
    assert Permissions.ROUTER_EXECUTE_NODE not in worker_token_permissions
