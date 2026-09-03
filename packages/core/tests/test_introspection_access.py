"""Project-scoped introspection permission checks."""

from __future__ import annotations

import pytest
from contextunity.core.permissions import Permissions
from contextunity.core.permissions.access import has_introspection_access


@pytest.mark.parametrize(
    ("permissions", "project_id", "allowed"),
    [
        ((Permissions.introspect("sample_project"),), "sample_project", True),
        ((Permissions.introspect("sample_project"),), "acme", False),
        ((Permissions.register("sample_project"),), "sample_project", True),
        ((Permissions.ROUTER_INTROSPECT,), "sample_project", False),
        ((Permissions.ADMIN_ALL,), "sample_project", True),
    ],
)
def test_introspect_project_permission(
    permissions: tuple[str, ...],
    project_id: str,
    allowed: bool,
) -> None:
    assert has_introspection_access(permissions, project_id) is allowed
