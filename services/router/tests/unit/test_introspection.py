"""Tenant authorization contract for IntrospectRegistrations prompt lookup."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock

import pytest
from contextunity.core import ContextUnit, contextunit_pb2
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken

from contextunity.router.service.mixins.introspection import IntrospectionMixin

pytestmark = pytest.mark.unit


@pytest.fixture
def tenant_a_introspector() -> Iterator[None]:
    token = ContextToken(
        token_id="introspector",
        permissions=(Permissions.ROUTER_INTROSPECT, Permissions.introspect("proj")),
        allowed_tenants=("tenant-a",),
    )
    set_auth_context(VerifiedAuthContext.from_token(token, token_string="serialized"))
    try:
        yield
    finally:
        reset_auth_context()


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_prompt_lookup_rejects_a_tenant_outside_the_token(
    tenant_a_introspector: None,
) -> None:
    request = ContextUnit(
        payload={
            "project_id": "proj",
            "tenant_id": "tenant-b",
            "prompt_ref": "ref",
            "prompt_version": "v1",
        }
    ).to_protobuf(contextunit_pb2)

    with pytest.raises(SecurityError, match="Prompt lookup denied"):
        _ = await IntrospectionMixin().IntrospectRegistrations(request, MagicMock())
