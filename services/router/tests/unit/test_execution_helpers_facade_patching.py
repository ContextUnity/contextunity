"""Regression tests for legacy execution.helpers monkeypatch seams."""

from __future__ import annotations

import pytest
from contextunity.core import ContextToken

from contextunity.router.cortex.types import RegisteredProjectConfig
from contextunity.router.modules.observability.auto_tracer import BrainAutoTracer
from contextunity.router.service.mixins.execution import helpers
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
