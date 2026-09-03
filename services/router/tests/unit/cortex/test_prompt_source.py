from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

import pytest
from contextunity.core.authz.context import get_auth_context, reset_auth_context, set_auth_context
from contextunity.core.exceptions import SecurityError, TamperDetectedError
from contextunity.core.sdk.prompt_integrity import compute_prompt_version
from contextunity.core.tokens import ContextToken, ProjectBound

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.prompt_source import resolve_node_prompt
from contextunity.router.cortex.types import GraphState, require_graph_state

if TYPE_CHECKING:
    from contextunity.router.core.config import RouterConfig

    class _ShieldBackend(Protocol):
        read_requests: list[tuple[str, str]]

    class ShieldGrpcHarness(Protocol):
        backend: _ShieldBackend
        endpoint: str
        hmac_secret: str

        def authorization(
            self, permissions: tuple[str, ...], *, tenant_id: str = "tenant-a"
        ) -> None: ...

        async def seed_secret(
            self, path: str, value: str, *, tenant_id: str = "tenant-a"
        ) -> None: ...

        def close(self) -> None: ...

    PROJECT_ID: Final[str] = "router-project"
    TENANT_ID: Final[str] = "tenant-a"

    def router_config_for_shield_harness(endpoint: str, hmac_secret: str) -> RouterConfig: ...

    def start_shield_grpc_harness(tmp_path: Path) -> ShieldGrpcHarness: ...
else:
    from tests.integration_inproc.router_shield_client_grpc_support import (
        PROJECT_ID,
        TENANT_ID,
        ShieldGrpcHarness,
        router_config_for_shield_harness,
        start_shield_grpc_harness,
    )

CANONICAL_PROMPT = "Canonical Shield prompt"
PROMPT_WITH_TRAILING_NEWLINE = "Canonical Shield prompt\n"


def _token(*, tenants: tuple[str, ...] = (TENANT_ID,)) -> ContextToken:
    return ContextToken(
        token_id="node-token",
        user_id="test-user",
        project_binding=ProjectBound(PROJECT_ID),
        allowed_tenants=tenants,
        permissions=(
            "shield:secrets:read",
            "shield:secrets:read:tenant-a/api_keys/planner/model_secret_ref",
        ),
        agent_id=f"node:{PROJECT_ID}:planner",
    )


def _state(
    *,
    shield_enabled: bool = True,
    prompt_version: str | None = compute_prompt_version(CANONICAL_PROMPT),
    token_tenants: tuple[str, ...] = (TENANT_ID,),
    metadata_tenant_id: str | None = None,
    graph_scoped: bool = False,
    project_tenants: tuple[str, ...] = (TENANT_ID,),
) -> GraphState:
    node: dict[str, object] = {"name": "planner"}
    if prompt_version is not None:
        node["prompt_version"] = prompt_version
    state: dict[str, object] = {
        "__token__": _token(tenants=token_tenants),
        "metadata": {
            **({"tenant_id": metadata_tenant_id} if metadata_tenant_id is not None else {}),
            "project_config": {
                "project_id": PROJECT_ID,
                "allowed_tenants": list(project_tenants),
                "services": {"shield": {"enabled": shield_enabled}},
                "nodes": [node],
                "graph": {
                    "default": {
                        "config": {},
                        "nodes": (
                            [
                                {
                                    "name": "planner",
                                    "prompt_version": compute_prompt_version(CANONICAL_PROMPT),
                                    "graph_key": "default",
                                }
                            ]
                            if graph_scoped
                            else []
                        ),
                    }
                },
            },
        },
    }
    if graph_scoped:
        metadata = state["metadata"]
        assert isinstance(metadata, dict)
        metadata["graph_name"] = f"project:{PROJECT_ID}:default"
    return require_graph_state(state)


@pytest.fixture
def shield_runtime(tmp_path: Path) -> Iterator[ShieldGrpcHarness]:
    harness = start_shield_grpc_harness(tmp_path)
    previous_auth_context = get_auth_context()
    try:
        harness.authorization(("shield:secrets:read",))
        set_core_config(router_config_for_shield_harness(harness.endpoint, harness.hmac_secret))
        yield harness
    finally:
        reset_core_config()
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
        harness.close()


def _seed_prompt(harness: ShieldGrpcHarness, path: str, prompt: str) -> None:
    asyncio.run(harness.seed_secret(path, prompt, tenant_id=TENANT_ID))


@pytest.fixture(autouse=True)
def verified_token_context() -> Iterator[None]:
    """Bind prompt resolution to the verified runtime authority, not GraphState."""
    token_ref = set_current_access_token(_token())
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


@pytest.mark.inproc
def test_shield_enabled_prompt_resolves_through_public_grpc_client(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    assert resolve_node_prompt(_state(), "planner", "Injected manifest prompt") == CANONICAL_PROMPT
    assert shield_runtime.backend.read_requests == [(f"{PROJECT_ID}/prompts/planner", TENANT_ID)]


@pytest.mark.inproc
def test_shield_enabled_prompt_resolves_graph_scoped_path(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/default/planner", CANONICAL_PROMPT)
    state = _state(graph_scoped=True)

    assert resolve_node_prompt(state, "planner", "Injected manifest prompt") == CANONICAL_PROMPT
    assert shield_runtime.backend.read_requests == [
        (f"{PROJECT_ID}/prompts/default/planner", TENANT_ID)
    ]


@pytest.mark.inproc
def test_shield_enabled_prompt_preserves_trailing_newline(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(
        shield_runtime,
        f"{PROJECT_ID}/prompts/planner",
        PROMPT_WITH_TRAILING_NEWLINE,
    )

    assert (
        resolve_node_prompt(
            _state(prompt_version=compute_prompt_version(PROMPT_WITH_TRAILING_NEWLINE)),
            "planner",
            None,
        )
        == PROMPT_WITH_TRAILING_NEWLINE
    )


@pytest.mark.inproc
def test_shield_enabled_prompt_selects_active_tenant_through_grpc(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    token_ref = set_current_access_token(_token(tenants=("tenant-a", "tenant-b")))
    try:
        assert (
            resolve_node_prompt(
                _state(token_tenants=("tenant-a", "tenant-b"), metadata_tenant_id=TENANT_ID),
                "planner",
                "Injected manifest prompt",
            )
            == CANONICAL_PROMPT
        )
    finally:
        reset_current_access_token(token_ref)
    assert shield_runtime.backend.read_requests == [(f"{PROJECT_ID}/prompts/planner", TENANT_ID)]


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


@pytest.mark.inproc
def test_shield_enabled_missing_prompt_projects_grpc_failure_as_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    with pytest.raises(TamperDetectedError, match="no canonical prompt"):
        resolve_node_prompt(_state(), "planner", "Injected manifest prompt")


@pytest.mark.inproc
def test_shield_enabled_prompt_version_mismatch_projects_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    with pytest.raises(TamperDetectedError, match="prompt_version mismatch"):
        resolve_node_prompt(_state(prompt_version="deadbeef"), "planner", None)


@pytest.mark.inproc
def test_shield_enabled_missing_prompt_version_projects_tamper(
    shield_runtime: ShieldGrpcHarness,
) -> None:
    _seed_prompt(shield_runtime, f"{PROJECT_ID}/prompts/planner", CANONICAL_PROMPT)

    with pytest.raises(TamperDetectedError, match="missing prompt_version"):
        resolve_node_prompt(_state(prompt_version=None), "planner", None)


@pytest.mark.ordinary
def test_shield_disabled_prompt_returns_manifest_fallback() -> None:
    assert (
        resolve_node_prompt(_state(shield_enabled=False), "planner", "Manifest prompt")
        == "Manifest prompt"
    )


pytestmark = pytest.mark.unit
