"""Public secure-node prompt-integrity behavior."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Final, Protocol

import pytest
from contextunity.core.authz.context import (
    VerifiedAuthContext,
    get_auth_context,
    reset_auth_context,
    set_auth_context,
)
from contextunity.core.config.models import SharedConfig, SharedSecurityConfig
from contextunity.core.exceptions import TamperDetectedError
from contextunity.core.sdk.prompt_integrity import compute_prompt_version, sign_prompt
from contextunity.core.signing import HmacBackend
from contextunity.core.tokens import ContextToken, ProjectBound
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.config import reset_core_config, set_core_config
from contextunity.router.core.context import reset_current_access_token, set_current_access_token
from contextunity.router.cortex.prompt_source import resolve_node_prompt
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state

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

from .secure_node_test_support import _set_token, _sync_node, root_token

__all__ = ["_set_token", "root_token"]


def _core_config(*, platform_secret: str, shield_url: str = "") -> SharedConfig:
    return SharedConfig(
        local_mode=False,
        shield_url=shield_url,
        security=SharedSecurityConfig(platform_secret=platform_secret),
    )


def _state(
    *,
    prompt: str | None = None,
    signature: str | None = None,
    shield_enabled: bool = False,
    alternate_prompt: str | None = None,
    prompt_version: str | None = None,
    graph_scoped: bool = False,
    project_id: str = "test-project",
    tenant_id: str = "default",
) -> GraphState:
    node: dict[str, object] = {"name": "planner"}
    if signature is not None:
        node["prompt_signature"] = signature
    if prompt_version is not None:
        node["prompt_version"] = prompt_version
    graphs: dict[str, object] = {
        "default": {
            "config": {"planner_prompt": prompt} if prompt is not None else {},
            "nodes": [node] if graph_scoped else [],
        }
    }
    if alternate_prompt is not None:
        graphs["other"] = {
            "config": {"planner_prompt": alternate_prompt},
            "nodes": [],
        }
    project_config: dict[str, object] = {
        "project_id": project_id,
        "allowed_tenants": [tenant_id],
        "nodes": [node],
        "graph": graphs,
    }
    if shield_enabled:
        project_config["services"] = {"shield": {"enabled": True}}
    metadata: dict[str, object] = {"project_config": project_config}
    if graph_scoped:
        metadata["graph_name"] = f"project:{project_id}:default"
    return require_graph_state({"state": "init", "metadata": metadata})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_rejects_prompt_without_platform_secret(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A prompted OSS node fails closed without CU_PLATFORM_SECRET."""
    _ = _set_token
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret=""),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="CU_PLATFORM_SECRET"):
        await secure(_state(prompt="Use verified prompt only.", signature="registered"), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_accepts_active_graph_prompt_signed_by_platform_secret(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The active graph prompt verifies with the CU platform signing secret."""
    _ = _set_token
    prompt = "Use verified prompt only."
    signature = sign_prompt(prompt, HmacBackend("test-project", "s3cr3t"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret="s3cr3t"),
    )

    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(
        _state(
            prompt=prompt,
            signature=signature,
            alternate_prompt="Wrong graph prompt must not be verified.",
        ),
        {},
    )


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_rejects_prompt_with_stripped_signature(
    _set_token: ContextToken,
) -> None:
    """Removing a prompted node signature cannot skip integrity verification."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="no integrity signature"):
        await secure(_state(prompt="Injected unsigned prompt."), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_shield_project_skips_local_hmac(
    _set_token: ContextToken,
) -> None:
    """A Shield-configured project does not require a local HMAC signature."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(_state(prompt="Use Shield prompt.", shield_enabled=True), {})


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


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_shield_url_does_not_disable_oss_hmac(
    _set_token: ContextToken, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A URL alone cannot turn an OSS project into a Shield prompt project."""
    _ = _set_token
    prompt = "Signed by another secret."
    signature = sign_prompt(prompt, HmacBackend("test-project", "correct-secret"))
    monkeypatch.setattr(
        "contextunity.core.config.get_core_config",
        lambda: _core_config(platform_secret="wrong-secret", shield_url="shield:50054"),
    )
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    with pytest.raises(TamperDetectedError, match="signature does not match"):
        await secure(_state(prompt=prompt, signature=signature), {})


@pytest.mark.asyncio
@pytest.mark.ordinary
async def test_secure_node_without_prompt_skips_integrity_check(
    _set_token: ContextToken,
) -> None:
    """A node without a runtime prompt has no prompt-integrity obligation."""
    _ = _set_token
    secure = make_secure_node("planner", _sync_node, requires_llm=False)

    await secure(_state(), {})
