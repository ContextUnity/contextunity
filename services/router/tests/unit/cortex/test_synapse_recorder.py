from __future__ import annotations

from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import ContextUnitPayload, JsonDict

from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.node_observation import NodeExecutionObservation
from contextunity.router.cortex.synapse_recorder import record_node_execution_observation


class BrokenBrainClient:
    async def record_synapse(
        self,
        *,
        tenant_id: str | None = None,
        agent_id: str,
        action_type: str,
        action_data: JsonDict | None = None,
        action_data_ref: str | None = None,
        thought_trace_ref: str | None = None,
        content_hash: str | None = None,
        graph_name: str | None = None,
        graph_run_id: str | None = None,
        node_id: str | None = None,
        node_name: str | None = None,
        node_role: str = "worker",
        scope_path: str | None = None,
        context_summary: str | None = None,
        client_id: str | None = None,
        fault_class: str | None = None,
        status: str = "active",
        q_action: float = 0.5,
        q_hypothesis: float = 0.5,
        q_relevance: float = 0.5,
        metadata: JsonDict | None = None,
    ) -> ContextUnitPayload:
        raise ConnectionError("brain unavailable")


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
    monkeypatch: pytest.MonkeyPatch,
    access_token: ContextToken,
    observation: NodeExecutionObservation,
):
    dlq_path = tmp_path / "router-dlq0.jsonl"
    config = RouterConfig()
    config.memory.dlq0_path = str(dlq_path)
    set_core_config(config)
    monkeypatch.setattr(
        "contextunity.router.cortex.synapse_recorder.get_brain_client",
        lambda tenant_id, token: BrokenBrainClient(),
    )
    try:
        await record_node_execution_observation(observation, access_token=access_token)
    finally:
        reset_core_config()

    text = dlq_path.read_text(encoding="utf-8")
    assert "router.node.execution_synapse_write_failed" in text
    assert "synapse.post_node_record_failed" in text
    assert "idem-1" in text


class TestResolveTenantIdFailClosed:
    """Evidence attribution must stay inside the token's tenant scope."""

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

    def test_state_tenant_within_token_scope_is_used(self):
        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        assert _resolve_tenant_id(self._state("tenant_a"), self._token("tenant_a")) == "tenant_a"

    def test_state_tenant_outside_token_scope_is_refused(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        with pytest.raises(SecurityError, match="outside token scope"):
            _resolve_tenant_id(self._state("someone_else"), self._token("tenant_a", "tenant_b"))

    def test_missing_state_tenant_with_single_token_tenant_uses_it(self):
        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        assert _resolve_tenant_id(self._state(None), self._token("tenant_a")) == "tenant_a"

    def test_missing_state_tenant_with_multiple_token_tenants_is_refused(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        with pytest.raises(SecurityError, match="multiple allowed_tenants"):
            _resolve_tenant_id(self._state(None), self._token("tenant_a", "tenant_b"))

    def test_missing_state_tenant_with_empty_token_tenants_is_refused_not_crash(self):
        from contextunity.core.exceptions import SecurityError

        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        with pytest.raises(SecurityError, match="no allowed_tenants"):
            _resolve_tenant_id(self._state(None), self._token())

    def test_admin_all_token_honors_state_tenant(self):
        from contextunity.router.cortex.node_observation import _resolve_tenant_id

        token = self._token(permissions=("admin:all",))
        assert _resolve_tenant_id(self._state("tenant_a"), token) == "tenant_a"


def test_node_observation_uses_selected_conductor_model(access_token: ContextToken):
    from time import perf_counter

    from contextunity.router.cortex.node_observation import build_node_execution_observation

    observation = build_node_execution_observation(
        node_name="answer",
        node_spec={"name": "answer", "type": "llm", "model": "cheap-fast"},
        state={
            "tenant_id": "tenant_a",
            "metadata": {"graph_name": "tenant_a:chat"},
        },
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

    from contextunity.router.cortex.secure_node import make_secure_node

    dlq_path = tmp_path / "router-dlq0.jsonl"
    config = RouterConfig()
    config.memory.dlq0_path = str(dlq_path)
    config.memory.synapse_post_node_recording_enabled = True
    set_core_config(config)

    from contextunity.router.core.context import (
        reset_current_access_token,
        set_current_access_token,
    )

    # Multi-tenant token + state naming a tenant outside its scope →
    # _resolve_tenant_id refuses inside build_node_execution_observation.
    token = TokenBuilder().mint_root(
        user_ctx={},
        permissions=["tool:*", "brain:write"],
        ttl_s=3600,
        allowed_tenants=["tenant_a", "tenant_b"],
    )

    async def node_func(state, cfg):
        return {"final_output": {"ok": True}}

    secure = make_secure_node(
        "observed_node",
        node_func,
        {"pii_masking": False},
        requires_llm=False,
        pass_through_token=True,
    )
    state = {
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
