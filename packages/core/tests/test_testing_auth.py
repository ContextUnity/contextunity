"""Unit tests for ``contextunity.core.testing.auth``."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.sdk.identity import (
    get_allowed_tenants,
    get_project_id,
    reset_project_identity,
    set_project_identity,
)
from contextunity.core.signing import (
    HmacBackend,
    get_signing_backend,
    reset_signing_backend,
    set_signing_backend,
)
from contextunity.core.testing import mint_project_token, project_auth
from contextunity.core.tokens import ProjectBound

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("had_prior", [False, True], ids=["from-empty", "from-prior"])
@pytest.mark.parametrize("raise_inside", [False, True], ids=["normal-exit", "on-exception"])
def test_project_auth_restores_identity_and_backend(had_prior: bool, raise_inside: bool) -> None:
    reset_project_identity()
    reset_signing_backend()
    prior_backend = HmacBackend("prior-project", "prior-secret") if had_prior else None
    try:
        if prior_backend is not None:
            set_project_identity(project_id="prior-project", allowed_tenants=("prior-tenant",))
            set_signing_backend(prior_backend)

        def enter() -> None:
            with project_auth(project_id="proj-a", secret="secret-a", allowed_tenants=("tenant-a",)) as tokens:
                assert get_project_id() == "proj-a"
                assert get_allowed_tenants() == ("tenant-a",)
                active = get_signing_backend()
                assert isinstance(active, HmacBackend)
                assert active.project_id == "proj-a"
                token = mint_project_token(permissions=("worker:read",), builder=tokens)
                assert token.project_binding == ProjectBound("proj-a")
                assert token.allowed_tenants == ("tenant-a",)
                tokens.verify(token, required_permission="worker:read")
                if raise_inside:
                    raise RuntimeError("boom")

        if raise_inside:
            with pytest.raises(RuntimeError, match="boom"):
                enter()
        else:
            enter()

        if prior_backend is not None:
            assert get_project_id() == "prior-project"
            assert get_allowed_tenants() == ("prior-tenant",)
            assert get_signing_backend() is prior_backend
        else:
            assert get_project_id() == ""
            assert get_allowed_tenants() == ()
            with pytest.raises(ConfigurationError):
                get_signing_backend()
    finally:
        reset_signing_backend()
        reset_project_identity()


def test_mint_project_token_honors_explicit_overrides() -> None:
    token = mint_project_token(
        permissions=("tools:register:proj-b",),
        project_id="proj-b",
        allowed_tenants=("tenant-b",),
        user_id="user-b",
        ttl_s=60.0,
    )

    assert token.project_binding == ProjectBound("proj-b")
    assert token.allowed_tenants == ("tenant-b",)
    assert token.user_id == "user-b"
    assert token.has_permission("tools:register:proj-b")
