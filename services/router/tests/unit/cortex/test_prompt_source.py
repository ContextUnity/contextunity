import pytest
from contextunity.core.exceptions import SecurityError, TamperDetectedError
from contextunity.core.sdk.prompt_integrity import compute_prompt_version
from contextunity.core.tokens import ContextToken

from contextunity.router.cortex.prompt_source import resolve_node_prompt

CANONICAL_PROMPT = "Canonical Shield prompt"
PROMPT_WITH_TRAILING_NEWLINE = "Canonical Shield prompt\n"


def _state(
    *,
    shield_enabled: bool = True,
    prompt_version: str | None = compute_prompt_version(CANONICAL_PROMPT),
    token_tenants: tuple[str, ...] = ("tenant-b",),
    metadata_tenant_id: str | None = None,
) -> dict:
    node = {"name": "planner"}
    if prompt_version is not None:
        node["prompt_version"] = prompt_version
    return {
        "__token__": ContextToken(
            token_id="node-token",
            user_id="test-user",
            allowed_tenants=token_tenants,
            permissions=(
                "shield:secrets:read",
                "shield:secrets:read:tenant-b/api_keys/planner/model_secret_ref",
            ),
        ),
        "metadata": {
            **({"tenant_id": metadata_tenant_id} if metadata_tenant_id is not None else {}),
            "project_config": {
                "project_id": "sample_project",
                "allowed_tenants": ["tenant-a", "tenant-b"],
                "services": {"shield": {"enabled": shield_enabled}},
                "nodes": [node],
                "graph": {"default": {"config": {}, "nodes": []}},
            },
        },
    }


def test_shield_enabled_prompt_comes_from_shield(monkeypatch):
    calls: list[tuple[str, str | None]] = []

    def fake_get(path: str, *, tenant_id: str | None = None, shield_url=None):
        _ = shield_url
        calls.append((path, tenant_id))
        return CANONICAL_PROMPT

    monkeypatch.setattr("contextunity.router.service.shield_client.shield_get_secret", fake_get)

    prompt = resolve_node_prompt(_state(), "planner", "Injected manifest prompt")

    assert prompt == CANONICAL_PROMPT
    # No metadata.graph_name → legacy flat path
    assert calls == [("sample_project/prompts/planner", "tenant-b")]


def test_shield_enabled_prompt_uses_graph_scoped_path(monkeypatch):
    calls: list[tuple[str, str | None]] = []

    def fake_get(path: str, *, tenant_id: str | None = None, shield_url=None):
        _ = shield_url
        calls.append((path, tenant_id))
        return CANONICAL_PROMPT

    monkeypatch.setattr("contextunity.router.service.shield_client.shield_get_secret", fake_get)

    state = _state()
    # Active graph key "default" matches project_config.graph.default
    state["metadata"]["graph_name"] = "project:sample_project:default"
    state["metadata"]["project_config"]["graph"]["default"]["nodes"] = [
        {
            "name": "planner",
            "prompt_version": compute_prompt_version(CANONICAL_PROMPT),
            "graph_key": "default",
        }
    ]
    prompt = resolve_node_prompt(state, "planner", "Injected manifest prompt")

    assert prompt == CANONICAL_PROMPT
    assert calls == [("sample_project/prompts/default/planner", "tenant-b")]


def test_shield_enabled_prompt_validation_preserves_trailing_newline(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: PROMPT_WITH_TRAILING_NEWLINE,
    )

    prompt = resolve_node_prompt(
        _state(prompt_version=compute_prompt_version(PROMPT_WITH_TRAILING_NEWLINE)),
        "planner",
        None,
    )

    assert prompt == PROMPT_WITH_TRAILING_NEWLINE


def test_shield_enabled_prompt_uses_active_tenant(monkeypatch):
    calls: list[tuple[str, str | None]] = []

    def fake_get(path: str, *, tenant_id: str | None = None, shield_url=None):
        _ = shield_url
        calls.append((path, tenant_id))
        return CANONICAL_PROMPT

    monkeypatch.setattr("contextunity.router.service.shield_client.shield_get_secret", fake_get)

    prompt = resolve_node_prompt(
        _state(token_tenants=("tenant-a", "tenant-b"), metadata_tenant_id="tenant-b"),
        "planner",
        "Injected manifest prompt",
    )

    assert prompt == CANONICAL_PROMPT
    assert calls == [("sample_project/prompts/planner", "tenant-b")]


def test_shield_enabled_prompt_rejects_ambiguous_scope_without_active_tenant(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: pytest.fail("Shield should not be called"),
    )

    with pytest.raises(SecurityError, match="multiple allowed_tenants"):
        resolve_node_prompt(
            _state(token_tenants=("tenant-a", "tenant-b")),
            "planner",
            "Injected manifest prompt",
        )


def test_shield_enabled_prompt_rejects_active_tenant_outside_scope(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: pytest.fail("Shield should not be called"),
    )

    with pytest.raises(SecurityError, match="outside effective tenant scope"):
        resolve_node_prompt(
            _state(token_tenants=("tenant-a",), metadata_tenant_id="tenant-b"),
            "planner",
            "Injected manifest prompt",
        )


def test_shield_enabled_missing_prompt_fails_closed(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: None,
    )

    with pytest.raises(TamperDetectedError, match="no canonical prompt"):
        resolve_node_prompt(_state(), "planner", "Injected manifest prompt")


def test_shield_enabled_prompt_version_mismatch_fails_closed(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: CANONICAL_PROMPT,
    )

    with pytest.raises(TamperDetectedError, match="prompt_version mismatch"):
        resolve_node_prompt(_state(prompt_version="deadbeef"), "planner", None)


def test_shield_enabled_missing_prompt_version_fails_closed(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: CANONICAL_PROMPT,
    )

    with pytest.raises(TamperDetectedError, match="missing prompt_version"):
        resolve_node_prompt(_state(prompt_version=None), "planner", None)


def test_shield_disabled_prompt_uses_manifest_fallback(monkeypatch):
    monkeypatch.setattr(
        "contextunity.router.service.shield_client.shield_get_secret",
        lambda *args, **kwargs: pytest.fail("Shield should not be called"),
    )

    assert resolve_node_prompt(_state(shield_enabled=False), "planner", "Manifest prompt") == (
        "Manifest prompt"
    )


pytestmark = pytest.mark.unit
