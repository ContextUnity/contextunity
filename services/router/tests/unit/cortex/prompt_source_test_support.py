"""Prompt-source state, token, and verified-authority fixtures shared by both test layers."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from contextunity.core.sdk.prompt_integrity import compute_prompt_version
from contextunity.core.tokens import ContextToken, ProjectBound

from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.types import GraphState, require_graph_state

PROJECT_ID = "router"
TENANT_ID = "tenant-a"
CANONICAL_PROMPT = "Canonical Shield prompt"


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


@pytest.fixture(autouse=True)
def verified_token_context() -> Iterator[None]:
    """Bind prompt resolution to the verified runtime authority, not GraphState."""
    token_ref = set_current_access_token(_token())
    try:
        yield
    finally:
        reset_current_access_token(token_ref)


__all__ = [
    "CANONICAL_PROMPT",
    "PROJECT_ID",
    "TENANT_ID",
    "_state",
    "_token",
    "verified_token_context",
]
