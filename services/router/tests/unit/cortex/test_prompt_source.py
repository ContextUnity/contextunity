from __future__ import annotations

import pytest
from contextunity.core.exceptions import SecurityError, TamperDetectedError

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.prompt_source import resolve_node_prompt

from .prompt_source_test_support import _state, _token, verified_token_context

__all__ = ["verified_token_context"]


@pytest.mark.parametrize(
    ("token_tenants", "active_tenant", "message"),
    [
        (("tenant-a", "tenant-b"), None, "multiple allowed_tenants"),
        (("tenant-a",), "tenant-b", "outside effective tenant scope"),
    ],
)
@pytest.mark.ordinary
def test_shield_enabled_prompt_rejects_invalid_tenant_scope(
    token_tenants: tuple[str, ...], active_tenant: str | None, message: str
) -> None:
    token_ref = set_current_access_token(_token(tenants=token_tenants))
    try:
        with pytest.raises(SecurityError, match=message):
            resolve_node_prompt(
                _state(
                    token_tenants=token_tenants,
                    metadata_tenant_id=active_tenant,
                    project_tenants=token_tenants,
                ),
                "planner",
                "Injected manifest prompt",
            )
    finally:
        reset_current_access_token(token_ref)


@pytest.mark.parametrize("shield_value", ["", None])
@pytest.mark.ordinary
def test_shield_enabled_empty_prompt_never_falls_back_to_manifest(
    shield_value: str | None, monkeypatch: pytest.MonkeyPatch
) -> None:
    def empty_secret(path: str, *, tenant_id: str) -> str | None:
        del path, tenant_id
        return shield_value

    monkeypatch.setattr("contextunity.router.service.shield_client.shield_get_secret", empty_secret)

    with pytest.raises(TamperDetectedError, match="no canonical prompt"):
        resolve_node_prompt(_state(), "planner", "Injected manifest prompt")


@pytest.mark.ordinary
def test_shield_disabled_prompt_returns_manifest_fallback() -> None:
    assert (
        resolve_node_prompt(_state(shield_enabled=False), "planner", "Manifest prompt")
        == "Manifest prompt"
    )


pytestmark = pytest.mark.unit
