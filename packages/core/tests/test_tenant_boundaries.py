"""Tenant identifier deny/allow and token selector fail-closed boundaries."""

from __future__ import annotations

import pytest
from contextunity.core.authz import resolve_token_tenant
from contextunity.core.exceptions import ConfigurationError, SecurityError
from contextunity.core.manifest.models import ProjectSection
from contextunity.core.tenant_policy import (
    DOC_TENANT_ID,
    SYSTEM_TENANT_ID,
    TEST_TENANT_ID,
    is_concrete_tenant_id,
    resolve_documentation_tenant,
    validate_tenant_id,
)
from contextunity.core.tokens import ContextToken
from pydantic import ValidationError

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "payload",
    (
        {"id": "_private", "name": "Example"},
        {"id": DOC_TENANT_ID, "name": "Example"},
        {"id": TEST_TENANT_ID, "name": "Example"},
        {"id": SYSTEM_TENANT_ID, "name": "Example"},
        {"id": "example", "name": "Example", "allowed_tenants": ["_private"]},
        {"id": "example", "name": "Example", "allowed_tenants": [DOC_TENANT_ID]},
    ),
    ids=(
        "unknown_underscore_project_id",
        "reserved_doc_project_id",
        "reserved_test_project_id",
        "reserved_system_project_id",
        "unknown_underscore_allowed_tenant",
        "reserved_doc_allowed_tenant",
    ),
)
def test_reserved_identifier_is_rejected_in_project_scope(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ProjectSection.model_validate(payload)


@pytest.mark.parametrize(
    ("tenant_id", "allow_reserved", "expected"),
    (
        (DOC_TENANT_ID, True, DOC_TENANT_ID),
        (TEST_TENANT_ID, True, TEST_TENANT_ID),
        (SYSTEM_TENANT_ID, True, SYSTEM_TENANT_ID),
        ("tenant-a", False, "tenant-a"),
        ("  tenant-a  ", True, "tenant-a"),
        ("", True, None),
        (" ", True, None),
        ("_private", True, None),
        (DOC_TENANT_ID, False, None),
    ),
    ids=(
        "doc_reserved_opt_in",
        "test_reserved_opt_in",
        "system_reserved_opt_in",
        "ordinary_project_without_reserved",
        "ordinary_project_strips_whitespace",
        "empty_rejected",
        "whitespace_rejected",
        "unknown_underscore_rejected_even_when_reserved_allowed",
        "reserved_doc_rejected_without_opt_in",
    ),
)
def test_platform_identifier_is_accepted_only_when_explicitly_reserved(
    tenant_id: str,
    allow_reserved: bool,
    expected: str | None,
) -> None:
    if expected is None:
        with pytest.raises(ConfigurationError):
            validate_tenant_id(tenant_id, allow_reserved=allow_reserved)
        return
    assert validate_tenant_id(tenant_id, allow_reserved=allow_reserved) == expected


@pytest.mark.parametrize(
    ("tenant_id", "concrete"),
    (
        ("", False),
        (" ", False),
        ("*", False),
        ("system", False),
        ("project", False),
        ("system:worker", False),
        ("project:worker", False),
        ("tenant-a", True),
    ),
    ids=(
        "empty",
        "whitespace",
        "wildcard",
        "system_alias",
        "project_alias",
        "system_prefixed",
        "project_prefixed",
        "ordinary_project",
    ),
)
def test_ordinary_data_scope_requires_concrete_tenant_id(tenant_id: str, concrete: bool) -> None:
    assert is_concrete_tenant_id(tenant_id) is concrete


@pytest.mark.parametrize(
    ("configured", "expected"),
    (
        (DOC_TENANT_ID, DOC_TENANT_ID),
        (TEST_TENANT_ID, TEST_TENANT_ID),
        ("_invalid", TEST_TENANT_ID),
        ("tenant-a", TEST_TENANT_ID),
    ),
    ids=("doc_passthrough", "test_passthrough", "unknown_reserved_fallback", "ordinary_project_fallback"),
)
def test_documentation_scope_falls_back_to_test_storage(configured: str, expected: str) -> None:
    assert resolve_documentation_tenant(configured) == expected


@pytest.mark.parametrize(
    ("token", "requested_tenant_id", "expected", "error_match"),
    (
        (
            ContextToken(token_id="single", allowed_tenants=("tenant-a",)),
            None,
            "tenant-a",
            None,
        ),
        (
            ContextToken(token_id="multi", allowed_tenants=("tenant-a", "tenant-b")),
            "tenant-a",
            "tenant-a",
            None,
        ),
        (
            ContextToken(token_id="docs", allowed_tenants=(DOC_TENANT_ID,)),
            DOC_TENANT_ID,
            DOC_TENANT_ID,
            None,
        ),
        (
            ContextToken(token_id="admin", permissions=("admin:all",)),
            "tenant-b",
            "tenant-b",
            None,
        ),
        (
            ContextToken(token_id="multi", allowed_tenants=("tenant-a", "tenant-b")),
            None,
            None,
            "multiple allowed_tenants",
        ),
        (
            ContextToken(token_id="empty"),
            None,
            None,
            "no allowed_tenants",
        ),
        (
            ContextToken(token_id="scoped", allowed_tenants=("tenant-a",)),
            "tenant-b",
            None,
            "outside token scope",
        ),
        (None, "payload-tenant", None, "verified ContextToken"),
    ),
    ids=(
        "single_tenant_implicit",
        "explicit_selector_authorized",
        "reserved_selector_authorized",
        "admin_all_may_name_any_tenant",
        "multi_tenant_requires_selector",
        "empty_scope_fails_closed",
        "explicit_selector_unauthorized",
        "missing_token_never_adopts_payload",
    ),
)
def test_resolve_token_tenant_selector(
    token: ContextToken | None,
    requested_tenant_id: str | None,
    expected: str | None,
    error_match: str | None,
) -> None:
    if error_match is not None:
        with pytest.raises(SecurityError, match=error_match):
            resolve_token_tenant(
                token,
                requested_tenant_id=requested_tenant_id,
                boundary="test",
            )
        return
    assert (
        resolve_token_tenant(
            token,
            requested_tenant_id=requested_tenant_id,
            boundary="test",
        )
        == expected
    )
