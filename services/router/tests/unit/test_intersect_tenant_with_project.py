"""Unit tests for ``_intersect_tenant_with_project``.

These tests pin the tenant ∩ project allowed_tenants intersection contract
introduced to prevent multi-tenant token scope confusion when projects
have distinct ``allowed_tenants`` in the manifest.
"""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError

from contextunity.router.cortex.types.project import RegisteredProjectConfig
from contextunity.router.service.mixins.execution.helpers import (
    _intersect_tenant_with_project,
    _require_project_binding,
)


def _parent_token(*tenants: str) -> ContextToken:
    return ContextToken(
        token_id="t1",
        permissions=("tool:read",),
        allowed_tenants=tenants,
    )


def _project_config(
    *, allowed_tenants: list[str] | None = None, project_id: str | None = None
) -> RegisteredProjectConfig:
    config: RegisteredProjectConfig = {"graph": {}}
    if allowed_tenants is not None:
        config["allowed_tenants"] = allowed_tenants
    if project_id is not None:
        config["project_id"] = project_id
    return config


def test_intersect_returns_tenant_id_when_member_of_project_tenants() -> None:
    project_config = _project_config(allowed_tenants=["sample_project", "sample_project-staging"])
    token = _parent_token("sample_project", "sample_project-staging")
    assert (
        _intersect_tenant_with_project(token, "sample_project", project_config) == "sample_project"
    )


def test_intersect_rejects_instead_of_switching_to_first_overlap() -> None:
    project_config = _project_config(allowed_tenants=["sample_project-staging"])
    token = _parent_token("sample_project", "sample_project-staging")
    with pytest.raises(SecurityError, match="rejected at execution ingress"):
        _intersect_tenant_with_project(token, "sample_project", project_config)


def test_intersect_raises_when_token_outside_project_scope() -> None:
    project_config = _project_config(allowed_tenants=["other-tenant"])
    token = _parent_token("sample_project", "sample_project-staging")
    with pytest.raises(SecurityError, match="not covered by"):
        _intersect_tenant_with_project(token, "sample_project", project_config)


def test_intersect_falls_back_to_project_id_when_no_tenants_declared() -> None:
    project_config = _project_config(project_id="my-project")
    token = _parent_token("my-project")
    assert _intersect_tenant_with_project(token, "my-project", project_config) == "my-project"


def test_intersect_raises_on_none_token() -> None:
    project_config = _project_config(project_id="my-project")
    with pytest.raises(SecurityError, match="valid token"):
        _intersect_tenant_with_project(None, "my-project", project_config)


def test_intersect_raises_on_token_without_tenants() -> None:
    project_config = _project_config(project_id="my-project")
    token = ContextToken(
        token_id="t1",
        permissions=("tool:read",),
        allowed_tenants=(),
    )
    with pytest.raises(SecurityError, match="no allowed_tenants"):
        _intersect_tenant_with_project(token, "my-project", project_config)


def test_project_binding_rejects_foreign_project_even_with_shared_tenant() -> None:
    token = ContextToken(
        token_id="project-a",
        project_binding=ProjectBound("project-a"),
        allowed_tenants=("shared-tenant",),
    )

    with pytest.raises(SecurityError, match="does not match execution project"):
        _require_project_binding(token, "project-b")


def test_project_binding_rejects_admin_all_bypass() -> None:
    token = ContextToken(
        token_id="project-a-admin",
        project_binding=ProjectBound("project-a"),
        permissions=("admin:all",),
        allowed_tenants=("shared-tenant",),
    )

    with pytest.raises(SecurityError, match="does not match execution project"):
        _require_project_binding(token, "project-b")


def test_project_binding_accepts_exact_project() -> None:
    token = ContextToken(
        token_id="project-a",
        project_binding=ProjectBound("project-a"),
        allowed_tenants=("shared-tenant",),
    )

    _require_project_binding(token, "project-a")


pytestmark = pytest.mark.ordinary
