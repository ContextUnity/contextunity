"""Shared actions and token fixtures for secure-node execution tests."""

from collections.abc import Generator, Sequence
from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.core.context import (
    init_provenance_accumulator,
    reset_current_access_token,
    reset_provenance_accumulator,
    set_current_access_token,
)
from contextunity.router.cortex.types import GraphState, StateUpdate, require_graph_state

# ── Fixtures ──────────────────────────────────────────────────────────────


@pytest.fixture(name="root_token")
def root_token() -> ContextToken:
    """Broad-permission root token for testing capability stripping."""
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=[
            "router:execute",
            "shield:secrets:read",
            "shield:secrets:read:default/api_keys/planner/model_secret_ref",
            "brain:search",
            "tool:medical_sql",
            "tool:medical_sql:execute",
            "privacy:anonymize",
            "privacy:deanonymize",
            "privacy:check_pii",
        ],
        ttl_s=3600,
        allowed_tenants=["default"],
    )


@pytest.fixture(name="_set_token")
def _set_token(root_token: ContextToken) -> Generator[ContextToken, None, None]:
    """Context manager that sets and cleans up token + provenance."""
    token_ref = set_current_access_token(root_token)
    accum_ref = init_provenance_accumulator()
    yield root_token
    reset_provenance_accumulator(accum_ref)
    reset_current_access_token(token_ref)


@pytest.fixture
def _tenant_scope_default() -> None:
    """Compatibility marker; tests must provide real tenant configuration."""


@pytest.fixture
def _enable_post_node_recording(tmp_path: Path) -> Generator[None, None, None]:
    config = RouterConfig()
    config.memory.synapse_post_node_recording_enabled = True
    config.memory.dlq0_path = str(tmp_path / "router-dlq0.jsonl")
    set_core_config(config)
    yield
    reset_core_config()


def _sync_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Return a public synchronous execution result."""
    _ = state, config
    return {"result": "ok", "execution_mode": "sync"}


async def _async_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    _ = state, config
    return {"result": "async_ok", "execution_mode": "async"}


@pytest.fixture
def multi_tenant_root_token() -> ContextToken:
    """Root token spanning three tenants — enough to exercise graph- and
    node-level narrowing as two distinct, monotonically decreasing steps."""
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "test-user"},
        permissions=[
            "router:execute",
            "privacy:anonymize",
            "privacy:deanonymize",
            "privacy:check_pii",
        ],
        ttl_s=3600,
        allowed_tenants=["tenant-a", "tenant-b", "tenant-c"],
    )


@pytest.fixture
def _set_multi_tenant_token(
    multi_tenant_root_token: ContextToken,
) -> Generator[ContextToken, None, None]:
    token_ref = set_current_access_token(multi_tenant_root_token)
    accum_ref = init_provenance_accumulator()
    yield multi_tenant_root_token
    reset_provenance_accumulator(accum_ref)
    reset_current_access_token(token_ref)


def _attenuation_entries(history: Sequence[str | tuple[str, ...]]) -> list[str]:
    return [
        entry for entry in history if isinstance(entry, str) and entry.startswith("attenuation:")
    ]


class RecordingBrainClient:
    """Typed external Brain boundary that records submitted synapse payloads."""

    def __init__(self, *, failure: BaseException | None = None) -> None:
        self.calls: list[dict[str, object]] = []
        self._failure = failure

    async def record_synapse(self, **kwargs: object) -> object:
        self.calls.append(kwargs)
        if self._failure is not None:
            raise self._failure
        return object()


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


__all__ = [
    "_async_node",
    "_attenuation_entries",
    "_enable_post_node_recording",
    "_set_multi_tenant_token",
    "_set_token",
    "_state",
    "_sync_node",
    "_tenant_scope_default",
    "RecordingBrainClient",
    "multi_tenant_root_token",
    "root_token",
]
