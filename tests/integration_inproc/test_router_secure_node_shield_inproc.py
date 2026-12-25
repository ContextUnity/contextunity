"""Secure-node prompt integrity against a real in-process Shield."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    get_auth_context,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.exceptions import TamperDetectedError
from contextunity.core.sdk.prompt_integrity import compute_prompt_version
from contextunity.core.tokens import ContextToken, ProjectBound
from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.prompt_source import resolve_node_prompt
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import GraphState, StateUpdate
from langchain_core.runnables import RunnableConfig

from services.router.tests.unit.cortex.prompt_source_test_support import PROJECT_ID, TENANT_ID
from services.router.tests.unit.cortex.secure_node_test_support import _set_token, _state, _sync_node, root_token
from tests.integration_inproc.router_shield_client_grpc_support import (
    ShieldGrpcHarness,
    router_config_for_shield_harness,
    start_shield_grpc_harness,
)

pytestmark = [pytest.mark.integration, pytest.mark.inproc]
__all__ = ["_set_token", "root_token"]


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_secure_node_shield_prompt_source_uses_production_get_secret_path_and_tenant(
    _set_token: ContextToken,
    tmp_path: Path,
) -> None:
    """The public Shield prompt source receives the graph-scoped project/node path."""
    resolved_prompts: list[str | None] = []
    previous_auth_context = get_auth_context()

    def resolve_shield_prompt(state: GraphState, config: RunnableConfig) -> StateUpdate:
        resolved_prompts.append(resolve_node_prompt(state, "planner"))
        return _sync_node(state, config)

    harness: ShieldGrpcHarness = start_shield_grpc_harness(tmp_path)
    try:
        harness.authorization(("shield:secrets:read",))
        token_ref = set_current_access_token(
            replace(
                _set_token,
                project_binding=ProjectBound(PROJECT_ID),
                allowed_tenants=(TENANT_ID,),
                agent_id=f"node:{PROJECT_ID}:planner",
            )
        )
        try:
            set_core_config(router_config_for_shield_harness(harness.endpoint, harness.hmac_secret))
            await harness.seed_secret(
                f"{PROJECT_ID}/prompts/default/planner",
                "Canonical Shield prompt",
                tenant_id=TENANT_ID,
            )
            secure = make_secure_node(
                "planner",
                resolve_shield_prompt,
                {"name": "planner", "type": "llm", "prompt_ref": "src/prompts.py::PLANNER"},
                requires_llm=True,
            )

            await secure(
                _state(
                    shield_enabled=True,
                    prompt_version=compute_prompt_version("Canonical Shield prompt"),
                    graph_scoped=True,
                    project_id=PROJECT_ID,
                    tenant_id=TENANT_ID,
                ),
                {},
            )
        finally:
            reset_core_config()
            reset_current_access_token(token_ref)
    finally:
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
        harness.close()

    assert resolved_prompts == ["Canonical Shield prompt"]
    assert harness.backend.read_requests == [(f"{PROJECT_ID}/prompts/default/planner", TENANT_ID)]


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_secure_node_shield_prompt_failure_restores_sentinel_auth_context(
    _set_token: ContextToken,
    tmp_path: Path,
) -> None:
    """A rejected Shield prompt restores the caller auth context during cleanup."""
    sentinel_token = ContextToken(
        token_id="sentinel",
        project_binding=ProjectBound(PROJECT_ID),
        permissions=("shield:secrets:read",),
        allowed_tenants=(TENANT_ID,),
        agent_id=f"node:{PROJECT_ID}:planner",
    )
    sentinel = VerifiedAuthContext.from_token(
        sentinel_token,
        "sentinel-token",
        project_binding=ProjectBound(PROJECT_ID),
    )
    previous_auth_context = get_auth_context()
    set_auth_context(sentinel)
    harness = start_shield_grpc_harness(tmp_path)
    try:
        harness.authorization(("shield:secrets:read",))

        def resolve_shield_prompt(state: GraphState, config: RunnableConfig) -> StateUpdate:
            _ = resolve_node_prompt(state, "planner")
            return _sync_node(state, config)

        token_ref = set_current_access_token(
            replace(
                _set_token,
                project_binding=ProjectBound(PROJECT_ID),
                allowed_tenants=(TENANT_ID,),
                agent_id=f"node:{PROJECT_ID}:planner",
            )
        )
        try:
            set_core_config(router_config_for_shield_harness(harness.endpoint, harness.hmac_secret))
            await harness.seed_secret(
                f"{PROJECT_ID}/prompts/default/planner",
                "Canonical Shield prompt",
                tenant_id=TENANT_ID,
            )
            secure = make_secure_node(
                "planner",
                resolve_shield_prompt,
                {"name": "planner", "type": "llm", "prompt_ref": "src/prompts.py::PLANNER"},
                requires_llm=True,
            )

            with pytest.raises(TamperDetectedError, match="prompt_version mismatch"):
                await secure(
                    _state(
                        shield_enabled=True,
                        prompt_version="mismatched-version",
                        graph_scoped=True,
                        project_id=PROJECT_ID,
                        tenant_id=TENANT_ID,
                    ),
                    {},
                )
        finally:
            reset_core_config()
            reset_current_access_token(token_ref)
    finally:
        set_auth_context(sentinel)
        harness.close()

    try:
        assert get_auth_context() is sentinel
    finally:
        if previous_auth_context is None:
            reset_auth_context()
        else:
            set_auth_context(previous_auth_context)
