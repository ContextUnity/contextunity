"""Token-claim contract of the signed Engram service binding."""

from __future__ import annotations

import time

import pytest
from contextunity.core.engram_audience import TenantEngramAudience
from contextunity.core.engram_service_binding import EngramServiceBinding
from contextunity.core.project_binding import ProjectBound
from contextunity.core.tokens import TokenKind

_UUID4 = "0b8f5c1e-9a2d-4e7b-8c3e-1d2a3b4c5d6e"
_BINDING = EngramServiceBinding(
    issuer="contextunity.router",
    service_id="contextunity.router",
    purpose="engram_consolidation",
    tenant_id="t1",
    producer_project_id="p1",
    audience=TenantEngramAudience(kind="tenant", tenant_id="t1"),
)


@pytest.mark.parametrize(
    ("token_id", "kind", "error"),
    [
        (_UUID4, TokenKind.SERVICE, None),
        (_UUID4, None, None),
        (_UUID4, TokenKind.ROOT, "requires a service token"),
        (_UUID4, TokenKind.SESSION, "requires a service token"),
        (_UUID4.upper(), TokenKind.SERVICE, "UUIDv4"),
        (_UUID4.replace("-4e7b", "-1e7b"), TokenKind.SERVICE, "UUIDv4"),
        ("router-brain-service", None, "UUIDv4"),
    ],
)
def test_token_claims_require_uuid4_service_identity(token_id: str, kind: TokenKind | None, error: str | None) -> None:
    now = time.time()

    def validate() -> None:
        _BINDING.validate_token_claims(
            token_id=token_id,
            token_kind=kind,
            project_binding=ProjectBound("p1"),
            allowed_tenants=("t1",),
            permissions=("brain:engram:consolidate",),
            effective_permissions=frozenset({"brain:engram:consolidate"}),
            exp_unix=now + 60,
            iat=now,
            user_id=None,
            agent_id=None,
        )

    if error is None:
        validate()
        return
    with pytest.raises(ValueError, match=error):
        validate()


pytestmark = pytest.mark.ordinary
