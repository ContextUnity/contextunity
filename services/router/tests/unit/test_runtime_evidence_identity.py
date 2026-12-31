"""Tests for secured runtime-evidence identity resolution."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID, uuid4

import pytest
from contextunity.core import ContextToken, PlatformBound, ProjectBound, TokenBuilder
from contextunity.core import tokens as core_tokens
from contextunity.core.exceptions import SecurityError
from contextunity.core.search_cells import terminal_project_scope_path
from contextunity.core.signing import HmacBackend
from contextunity.core.token_utils import serialize_token, verify_token_string
from contextunity.core.tokens import (
    LEGACY_TOKEN_ID_COMPAT_ENABLED,
    TokenKind,
    is_canonical_token_id,
    mint_service_token,
    new_token_id,
)

from contextunity.router.modules.observability.evidence_validation import (
    validate_canonical_identifier,
)
from contextunity.router.modules.observability.run_evidence import EvidenceHash
from contextunity.router.service.mixins.execution.runtime_evidence_identity import (
    resolve_runtime_evidence_identity,
)

TRACE_ID = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
REGISTRATION_HASH = EvidenceHash("b" * 64)


def _token(
    *,
    token_id: str = "token-1",
    user_id: str | None = "user-1",
    project_id: str = "project-1",
) -> ContextToken:
    return ContextToken(
        token_id=token_id,
        user_id=user_id,
        project_binding=ProjectBound(project_id),
        allowed_tenants=("tenant-1",),
    )


def test_resolves_immutable_identity_and_matching_correlation() -> None:
    identity, correlation = resolve_runtime_evidence_identity(
        token=_token(),
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
        registration_hash=REGISTRATION_HASH,
    )

    assert identity.tenant_id == "tenant-1"
    assert identity.principal_id == "user-1"
    assert identity.project_id == "project-1"
    assert identity.graph_id == "graph-1"
    assert identity.trace_id is TRACE_ID
    assert identity.registration_hash is REGISTRATION_HASH
    assert identity.source_scope_path == terminal_project_scope_path(
        tenant_id="tenant-1",
        project_id="project-1",
    )
    assert correlation.run_id == identity.run_id
    assert correlation.trace_id is TRACE_ID
    assert identity.run_id != TRACE_ID


def test_generates_a_distinct_router_run_id_for_each_resolution() -> None:
    first, _ = resolve_runtime_evidence_identity(
        token=_token(),
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
    )
    second, _ = resolve_runtime_evidence_identity(
        token=_token(),
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
    )

    assert first.run_id != second.run_id
    assert first.run_id.version == 4
    assert second.run_id.version == 4


def _verify_signed(token: ContextToken) -> ContextToken | None:
    """Send a token through the Core sign and verify seam."""
    backend = HmacBackend("project-1", "test-secret-1234")
    return verify_token_string(serialize_token(token, backend=backend), backend)


def _resolved_principal(token: ContextToken) -> str:
    identity, _ = resolve_runtime_evidence_identity(
        token=token,
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
    )
    return identity.principal_id


def test_falls_back_to_verified_token_id_when_user_id_is_missing() -> None:
    identity, _ = resolve_runtime_evidence_identity(
        token=_token(user_id=None, token_id="service-token-1"),
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
    )

    assert identity.principal_id == "service-token-1"


def test_userless_service_token_principal_is_its_uuid4_token_id(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(core_tokens, "_service_token_cache", {})
    token = mint_service_token(
        "evidence-service",
        permissions=(),
        allowed_tenants=("tenant-1",),
        project_binding=ProjectBound("project-1"),
    )
    verified = _verify_signed(token)
    assert verified is not None

    identity, _ = resolve_runtime_evidence_identity(
        token=verified,
        tenant_id="tenant-1",
        project_id="project-1",
        graph_id="graph-1",
        trace_id=TRACE_ID,
    )

    assert token.user_id is None
    assert is_canonical_token_id(identity.principal_id)
    assert identity.principal_id == token.token_id
    assert (
        validate_canonical_identifier(identity.principal_id, field_name="principal_id")
        == token.token_id
    )


def _uuid_root_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        permissions=(),
        project_binding=ProjectBound("project-1"),
        allowed_tenants=("tenant-1",),
        ttl_s=60.0,
    )


def _uuid_session_token() -> ContextToken:
    return ContextToken(
        token_id=new_token_id(),
        token_kind=TokenKind.SESSION,
        project_binding=ProjectBound("project-1"),
    )


@pytest.mark.parametrize("issue", [_uuid_root_token, _uuid_session_token])
def test_userless_issued_token_principal_is_its_uuid4_token_id(
    issue: Callable[[], ContextToken],
) -> None:
    issued = issue()
    verified = _verify_signed(issued)

    assert verified is not None
    assert verified.user_id is None
    principal_id = _resolved_principal(verified)
    assert is_canonical_token_id(principal_id)
    assert principal_id == issued.token_id
    assert validate_canonical_identifier(principal_id, field_name="principal_id") == issued.token_id


@pytest.mark.parametrize(
    "token_id",
    ["tok-0123abcd", "session:project-1:1700000000", "worker-brain-service"],
)
def test_admitted_legacy_token_id_is_the_verbatim_principal(token_id: str) -> None:
    assert LEGACY_TOKEN_ID_COMPAT_ENABLED
    verified = _verify_signed(_token(token_id=token_id, user_id=None))

    assert verified is not None
    assert _resolved_principal(verified) == token_id


@pytest.mark.parametrize("user_id", ["alice@example.com", "user_123", "dr_ivanov"])
def test_user_principal_keeps_its_own_non_uuid_contract(user_id: str) -> None:
    verified = _verify_signed(_token(token_id=new_token_id(), user_id=user_id))

    assert verified is not None
    assert _resolved_principal(verified) == user_id


@pytest.mark.parametrize("principal", ["_leading", "-leading", "has space", "line\n", "a" * 129])
def test_rejects_malformed_principal(principal: str) -> None:
    # A legacy token ID never survives verification; a signed user ID is rejected at the identity.
    assert _verify_signed(_token(token_id=principal, user_id=None)) is None
    for token in (_token(token_id=principal, user_id=None), _token(user_id=principal)):
        with pytest.raises(ValueError, match="principal_id"):
            _resolved_principal(token)


@pytest.mark.parametrize("field_name", ["tenant_id", "project_id", "graph_id"])
def test_rejects_empty_resolved_authority(field_name: str) -> None:
    resolved = {
        "tenant_id": "tenant-1",
        "project_id": "project-1",
        "graph_id": "graph-1",
    }
    resolved[field_name] = ""

    with pytest.raises(SecurityError, match="non-empty"):
        resolve_runtime_evidence_identity(
            token=_token(),
            tenant_id=resolved["tenant_id"],
            project_id=resolved["project_id"],
            graph_id=resolved["graph_id"],
            trace_id=TRACE_ID,
        )


def test_rejects_missing_principal_identity() -> None:
    with pytest.raises(SecurityError, match="verified principal"):
        resolve_runtime_evidence_identity(
            token=_token(user_id=None, token_id=""),
            tenant_id="tenant-1",
            project_id="project-1",
            graph_id="graph-1",
            trace_id=TRACE_ID,
        )


def test_rejects_wrong_or_platform_project_binding() -> None:
    wrong_project = _token(project_id="project-2")
    platform_token = ContextToken(
        token_id="platform-token",
        user_id="admin-1",
        project_binding=PlatformBound(),
        allowed_tenants=("tenant-1",),
    )

    for token in (wrong_project, platform_token):
        with pytest.raises(SecurityError, match="project binding"):
            resolve_runtime_evidence_identity(
                token=token,
                tenant_id="tenant-1",
                project_id="project-1",
                graph_id="graph-1",
                trace_id=uuid4(),
            )


pytestmark = pytest.mark.ordinary
