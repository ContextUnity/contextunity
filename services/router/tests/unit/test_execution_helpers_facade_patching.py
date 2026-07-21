"""Regression tests for legacy execution.helpers monkeypatch seams."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core import ContextToken

from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.modules.tools import brain_trace_tools
from contextunity.router.modules.tools.schemas import TotalTokenUsage
from contextunity.router.service.mixins.execution import helpers
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    GraphResult,
    SecurityFlags,
)
from contextunity.router.service.payloads import ExecuteAgentPayload


def test_prepare_execution_reads_live_helpers_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Patching the original facade must still control the moved body."""
    calls: list[str] = []
    tracer = BrainAutoTracer()

    def resolve_config(
        configs: dict[str, RegisteredProjectConfig],
        tenant_id: str,
        *,
        project_id: str | None = None,
    ) -> RegisteredProjectConfig:
        _ = configs, tenant_id, project_id
        calls.append("config")
        return {"project_id": "project-1", "allowed_tenants": ["tenant-1"]}

    def resolve_project(agent_id: str | None) -> str | None:
        calls.append("project")
        return agent_id

    def require_binding(token: ContextToken | None, project_id: str) -> None:
        _ = token, project_id
        calls.append("binding")

    def intersect(
        token: ContextToken | None,
        tenant_id: str,
        project_config: RegisteredProjectConfig,
    ) -> str:
        _ = token, project_config
        calls.append("tenant")
        return tenant_id

    def tracer_factory() -> BrainAutoTracer:
        calls.append("tracer")
        return tracer

    monkeypatch.setattr(helpers, "get_registered_project_config", resolve_config)
    monkeypatch.setattr(helpers, "project_id_from_agent_id", resolve_project)
    monkeypatch.setattr(helpers, "_require_project_binding", require_binding)
    monkeypatch.setattr(helpers, "_intersect_tenant_with_project", intersect)
    monkeypatch.setattr(helpers, "BrainAutoTracer", tracer_factory)

    context = helpers.prepare_execution(
        ExecuteAgentPayload(agent_id="project-1", input={}),
        "tenant-1",
        ContextToken(token_id="token-1", allowed_tenants=("tenant-1",)),
        {},
    )

    assert calls == ["project", "config", "binding", "tenant", "tracer"]
    assert context.auto_tracer is tracer


@pytest.mark.asyncio
async def test_log_execution_trace_reads_live_helpers_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Trace projection patches on the original facade must remain effective."""
    calls: list[str] = []
    forwarded: dict[str, object] = {}

    def token_usage(auto_tracer: BrainAutoTracer, state: GraphResult) -> TotalTokenUsage:
        _ = auto_tracer, state
        calls.append("tokens")
        return {"input_tokens": 1, "output_tokens": 2, "total_cost": 0.5}

    def answer(result: GraphResult) -> str:
        _ = result
        calls.append("answer")
        return "patched-answer"

    def security_flags(guard_result: object, provenance: list[str], error: str) -> SecurityFlags:
        _ = guard_result, provenance, error
        calls.append("security")
        return {"pii_masking_enabled": True}

    def clean(metadata: ExecutionMetadata) -> ExecutionMetadata:
        calls.append("clean")
        return metadata

    async def trace_coroutine(**kwargs: object) -> None:
        forwarded.update(kwargs)

    monkeypatch.setattr(helpers, "merge_token_usage", token_usage)
    monkeypatch.setattr(helpers, "extract_answer", answer)
    monkeypatch.setattr(helpers, "_build_security_flags", security_flags)
    monkeypatch.setattr(helpers, "_clean_for_trace", clean)
    monkeypatch.setattr(
        brain_trace_tools,
        "log_execution_trace",
        SimpleNamespace(coroutine=trace_coroutine),
    )

    await helpers.log_execution_trace(
        auto_tracer=BrainAutoTracer(),
        result={},
        token=None,
        tenant_id="tenant-1",
        params=ExecuteAgentPayload(agent_id="agent-1", input={}),
        metadata=ExecutionMetadata(),
        effective_user_id=None,
        graph_name="graph-1",
        wall_ms=1,
        last_user_msg="question",
        guard_result=None,
        execution_input={"messages": []},
    )

    assert calls == ["tokens", "answer", "security", "clean"]
    assert forwarded["final_answer"] == "patched-answer"
    assert forwarded["security_flags"] == {"pii_masking_enabled": True}
