from __future__ import annotations

from pathlib import Path
from time import perf_counter

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.tokens import ContextToken, TokenBuilder

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.node_observation import (
    NodeExecutionObservation,
    build_node_execution_observation,
)
from contextunity.router.cortex.synapse_recorder import record_node_execution_observation
from contextunity.router.cortex.types.state import is_graph_state


@pytest.fixture
def access_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={"user_id": "user-1"},
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["tenant_a"],
    )


@pytest.fixture
def observation() -> NodeExecutionObservation:
    return {
        "tenant_id": "tenant_a",
        "agent_id": "agent-1",
        "action_type": "node_execution",
        "action_data": {"success": True, "duration_ms": 1, "result_keys": [], "error_type": None},
        "content_hash": "hash-1",
        "graph_name": "graph",
        "graph_run_id": "run-1",
        "node_id": "node-1",
        "node_name": "node-1",
        "node_role": "worker",
        "scope_path": "tenant_a.graph.node_1",
        "context_summary": "node_execution success=true result_keys=- error_type=-",
        "client_id": "pytest",
        "fault_class": None,
        "status": "active",
        "metadata": {"source": "router.secure_node", "idempotency_key": "idem-1"},
    }


@pytest.mark.asyncio
async def test_record_node_execution_observation_writes_dlq_on_brain_failure(
    tmp_path: Path,
    access_token: ContextToken,
    observation: NodeExecutionObservation,
):
    dlq_path = tmp_path / "router-dlq0.jsonl"
    config = RouterConfig(brain_url="127.0.0.1:1")
    config.memory.dlq0_path = str(dlq_path)
    set_core_config(config)
    try:
        await record_node_execution_observation(observation, access_token=access_token)
    finally:
        reset_core_config()

    text = dlq_path.read_text(encoding="utf-8")
    assert "router.node.execution_synapse_write_failed" in text
    assert "synapse.post_node_record_failed" in text
    assert "idem-1" in text


class TestPublicObservationTenantResolution:
    """Public observation construction must stay inside the token tenant scope."""

    def _state(self, tenant_id: str | None) -> dict[str, object]:
        state: dict[str, object] = {"metadata": {}}
        if tenant_id is not None:
            state["tenant_id"] = tenant_id
        return state

    def _token(
        self, *allowed: str, permissions: tuple[str, ...] = ("brain:write",)
    ) -> ContextToken:
        return TokenBuilder().mint_root(
            user_ctx={},
            permissions=permissions,
            ttl_s=3600,
            allowed_tenants=allowed,
        )

    def _build_observation(
        self, state: dict[str, object], token: ContextToken
    ) -> NodeExecutionObservation:
        assert is_graph_state(state)
        return build_node_execution_observation(
            node_name="observed_node",
            node_spec={"name": "observed_node"},
            state=state,
            token=token,
            started_at=perf_counter(),
            result={"final_output": {"ok": True}},
            error=None,
        )

    def test_public_observation_uses_state_tenant_within_token_scope(self):
        observation = self._build_observation(self._state("tenant_a"), self._token("tenant_a"))

        assert observation["tenant_id"] == "tenant_a"

    def test_public_observation_refuses_state_tenant_outside_token_scope(self):
        with pytest.raises(SecurityError, match="outside token scope"):
            self._build_observation(
                self._state("someone_else"), self._token("tenant_a", "tenant_b")
            )

    def test_public_observation_uses_single_allowed_tenant_when_state_missing(self):
        observation = self._build_observation(self._state(None), self._token("tenant_a"))

        assert observation["tenant_id"] == "tenant_a"

    def test_public_observation_refuses_ambiguous_missing_state_tenant(self):
        with pytest.raises(SecurityError, match="multiple allowed_tenants"):
            self._build_observation(self._state(None), self._token("tenant_a", "tenant_b"))

    def test_public_observation_refuses_missing_tenant_scope(self):
        with pytest.raises(SecurityError, match="no allowed_tenants"):
            self._build_observation(self._state(None), self._token())

    def test_public_observation_admin_all_honors_state_tenant(self):
        observation = self._build_observation(
            self._state("tenant_a"), self._token(permissions=("admin:all",))
        )

        assert observation["tenant_id"] == "tenant_a"


def test_node_observation_uses_selected_conductor_model(access_token: ContextToken):
    state = {
        "tenant_id": "tenant_a",
        "metadata": {"graph_name": "tenant_a:chat"},
    }
    assert is_graph_state(state)
    observation = build_node_execution_observation(
        node_name="answer",
        node_spec={"name": "answer", "type": "llm", "model": "cheap-fast"},
        state=state,
        token=access_token,
        started_at=perf_counter(),
        result={
            "final_output": {"ok": True},
            "dynamic": {"conductor": {"selected_model": "balanced"}},
        },
        error=None,
    )
    assert observation["action_data"]["model_id"] == "balanced"
    assert observation["scope_path"] == "tenant_a.tenant_a_chat.answer"


@pytest.mark.asyncio
async def test_observation_build_failure_writes_dlq_event(tmp_path: Path):
    """A build failure (e.g. unresolvable tenant) must leave a replayable
    DLQ-0 trace, same as a failed record — never just a log line."""
    from langchain_core.messages import HumanMessage
    from langchain_core.runnables import RunnableConfig

    from contextunity.router.cortex.secure_node import make_secure_node
    from contextunity.router.cortex.types.state import GraphState, StateUpdate

    dlq_path = tmp_path / "router-dlq0.jsonl"
    config = RouterConfig()
    config.memory.dlq0_path = str(dlq_path)
    config.memory.synapse_post_node_recording_enabled = True
    set_core_config(config)

    from contextunity.router.core.context import (
        reset_current_access_token,
        set_current_access_token,
    )

    # Multi-tenant token + state naming a tenant outside its scope must fail
    # inside the public observation-building path.
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=["tool:*", "brain:write"],
        ttl_s=3600,
        allowed_tenants=["tenant_a", "tenant_b"],
    )

    async def node_func(state: GraphState, config: RunnableConfig) -> StateUpdate:
        return {"final_output": {"ok": True}}

    secure = make_secure_node(
        "observed_node",
        node_func,
        {"pii_masking": False},
        requires_llm=False,
        pass_through_token=True,
    )
    state: dict[str, object] = {
        "tenant_id": "spoofed_tenant",
        "messages": [HumanMessage(content="hi")],
        "metadata": {
            "project_id": "p1",
            "project_config": {
                "project_id": "p1",
                "graph": {},
                "allowed_tenants": ["tenant_a", "tenant_b"],
            },
        },
        "__token__": token,
    }
    assert is_graph_state(state)
    token_ref = set_current_access_token(token)
    try:
        result = await secure(state, {})
    finally:
        reset_current_access_token(token_ref)
        reset_core_config()

    assert result["final_output"] == {"ok": True}
    text = dlq_path.read_text(encoding="utf-8")
    assert "router.node.observation_build_failed" in text
    assert "synapse.observation_build_failed" in text
    assert "observed_node" in text


pytestmark = pytest.mark.ordinary
