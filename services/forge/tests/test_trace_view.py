"""Tests for trace_view.build_trace_detail_context and builders.trace_detail_context."""

from __future__ import annotations

import json

import pytest
from contextunity.core.sdk.agentic_guidance import (
    AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
    trusted_agentic_guidance_artifact_v1,
)
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW

from contextunity.forge.dashboard.pages.builders import trace_detail_context
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context
from contextunity.forge.data.prompt_owner_client import PromptLookupResult

_GUIDANCE_RELEASE_ID = "2026.07.1"
_GUIDANCE_ARTIFACT_VERSION, _GUIDANCE_CONTENT_DIGEST = trusted_agentic_guidance_artifact_v1(
    _GUIDANCE_RELEASE_ID
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_trace() -> dict:
    """Build a realistic trace dict mimicking admin_get_trace_details output."""
    return {
        "id": "trace-abc-123",
        "agent_id": "router:dispatcher",
        "graph_name": "g:main",
        "timing_ms": 42000,
        "token_usage": {
            "input_tokens": 1000,
            "output_tokens": 500,
        },
        "tool_calls": [
            {"tool": "sql_query", "args": {"query": "SELECT 1"}},
        ],
        "security_flags": {
            "shield_enabled": False,
            "shield_mode": "passthrough",
            "pii_masking_enabled": False,
        },
        "provenance": [
            "prompt:llm_x:v3",
            "pii:masked",
        ],
        "metadata": {
            "model_key": "anthropic/claude-4.5-sonnet",
            "iterations": 2,
            "message_count": 4,
            "steps": [
                {
                    "is_group": True,
                    "node": "invoke_llm",
                    "children": [
                        {
                            "type": "tool_call",
                            "tool": "sql_query",
                            "args_json": '{"query": "SELECT 1"}',
                            "result_json": '{"rows": []}',
                            "has_result": True,
                            "tokens_in": 300,
                            "tokens_out": 100,
                        },
                        {
                            "type": "assistant",
                            "tool": "llm_x",
                            "args_json": '"Done."',
                            "tokens_in": 700,
                            "tokens_out": 400,
                        },
                    ],
                }
            ],
        },
    }


def _make_execution_trace() -> dict:
    return {
        "id": "trace-v1",
        "tenant_id": "tenant-a",
        "project_id": "project-1",
        "trace_schema_version": "contextunity.execution-trace/v3",
        "agent_id": "router:planner",
        "graph_name": "project:project-1:planner",
        "timing_ms": 40,
        "token_usage": {
            "input_tokens": 12,
            "output_tokens": 5,
            "cost_micros": 321,
        },
        "steps": [
            {
                "sequence": 0,
                "attempt_id": "10000000-0000-4000-8000-000000000001",
                "kind": "model",
                "name": "planner",
                "status": "succeeded",
                "duration_ms": 20,
                "usage": {
                    "input_tokens": 12,
                    "output_tokens": 5,
                    "cost_micros": 321,
                    "provider_details": {
                        "schema_id": "openai.responses.usage/v1",
                        "values": {"openai.cached_input_tokens": 7},
                    },
                },
                "guidance_evidence": {
                    "origin": "graph_llm_node",
                    "purpose": "agentic_reasoning",
                    "mode": "required",
                    "outcome": "applied_once",
                    "policy_version": "v1",
                    "policy_digest": AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
                    "descriptor": {
                        "artifact_id": "core.agentic-ethos",
                        "artifact_version": _GUIDANCE_ARTIFACT_VERSION,
                        "content_digest": _GUIDANCE_CONTENT_DIGEST,
                        "release_id": _GUIDANCE_RELEASE_ID,
                    },
                },
            }
        ],
        "prompt_evidence": [
            {
                "role": "user",
                "redacted_preview": USER_PROMPT_REDACTED_PREVIEW,
                "redaction_policy_version": "contextunity.redaction/v1",
            },
            {
                "role": "system",
                "prompt_ref": "prompts/planner.yaml",
                "prompt_version": "sha256:abc",
                "redacted_preview": "registered system prompt",
                "redaction_policy_version": "contextunity.redaction/v1",
            },
        ],
        "metadata": {
            "steps": [{"tool_args": {"prompt": "forbidden raw prompt"}}],
            "user_query": "forbidden metadata prompt",
        },
        "security_flags": {},
    }


class FakeClient:
    """Minimal fake BrainAdminClient that returns a fixed trace dict."""

    def __init__(self, trace: dict) -> None:
        self._trace = trace
        self.artifact_calls: list[tuple[str, str, str]] = []

    async def admin_get_trace_details(self, trace_id: str, *, tenant_id: str | None = None) -> dict:
        return self._trace

    async def query_conversation_history(self, **_: object) -> list[dict]:
        return []

    async def get_session_traces(self, session_id: str, **_: object) -> list[dict]:
        return []

    async def get_cells(self, **_: object) -> list[dict]:
        return []

    async def get_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        artifact_id: str,
    ) -> dict:
        self.artifact_calls.append((tenant_id, project_id, artifact_id))
        return {"artifact_id": artifact_id, "storage_state": "hot"}

    async def close(self) -> None:
        pass


class FakePromptOwner:
    def __init__(self, result: PromptLookupResult, *, raises: bool = False) -> None:
        self.result = result
        self.raises = raises
        self.calls: list[tuple[str, str, str, str]] = []

    async def lookup_system_prompt(
        self,
        *,
        tenant_id: str,
        project_id: str,
        prompt_ref: str,
        prompt_version: str,
    ) -> PromptLookupResult:
        self.calls.append((tenant_id, project_id, prompt_ref, prompt_version))
        if self.raises:
            raise RuntimeError("router unavailable")
        return self.result


# ---------------------------------------------------------------------------
# Sync tests against build_trace_detail_context
# ---------------------------------------------------------------------------


def test_session_traces_enriched_with_short_id_and_current() -> None:
    trace = _make_trace()
    session = [
        {"id": "trace-abc-123", "timing_ms": 100, "created_at": "2026-01-01T00:00:00"},
        {"id": "other-trace-id", "timing_ms": 200, "created_at": "2026-01-01T00:01:00"},
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", session_traces=session)
    rows = ctx["session_traces"]
    assert rows[0]["short_id"] == "trace-abc-12…"
    assert rows[0]["is_current"] is True
    assert rows[1]["is_current"] is False


def test_trace_detail_template_renders_graph_journey() -> None:
    from contextunity.forge.dashboard.jinja_env import make_jinja_env
    from contextunity.forge.dashboard.json_convert import to_json_object

    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    template_ctx = to_json_object({k: v for k, v in ctx.items() if k not in {"active_nav"}})

    class _Req:
        def url_for(self, name: str, **kwargs: object) -> str:
            if kwargs:
                return f"/{name}/{kwargs.get('trace_id', '')}"
            return f"/{name}/"

    env = make_jinja_env()
    tpl = env.get_template("dashboard/grid_templates/trace_detail_body.html")
    html = tpl.render(request=_Req(), **template_ctx)
    assert "Graph Journey" in html
    assert "cu-timeline" in html
    assert "CONTEXTTOKEN" in html


def test_cost_usd_positive() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["cost_usd"] > 0, f"expected positive cost, got {ctx['cost_usd']}"


def test_duration_class_rose_for_42s() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-rose", (
        f"expected cu-badge-rose for 42000ms, got {ctx['trace']['duration_class']}"
    )


def test_pii_masking_enabled_from_provenance() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["pii_masking_enabled"] is True


def test_agent_display_and_service() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["agent_service"] == "router"
    assert ctx["trace"]["agent_display"] == "Dispatcher"


def test_messages_flow_json_non_empty_and_has_assistant() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    flow = json.loads(ctx["messages_flow_json"])
    assert isinstance(flow, list)
    assert len(flow) >= 2
    roles = [m.get("role") for m in flow]
    assert "assistant" in roles, f"No assistant message found; roles={roles}"


def test_graph_info_json_structure() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    info = json.loads(ctx["graph_info_json"])
    assert isinstance(info, dict)
    assert "name" in info
    assert "tokens_total" in info
    assert "graph_flow" in info


def test_none_trace_returns_empty_shell() -> None:
    ctx = build_trace_detail_context(None, "x")
    assert ctx["messages_flow_json"] == "[]"
    assert ctx["graph_info_json"] == "{}"
    assert ctx["cost_usd"] == 0.0
    assert ctx["trace"] is None


def test_conversation_records_remain_canonical() -> None:
    trace = _make_trace()
    records = [
        {
            "record_id": "11111111-1111-4111-8111-111111111111",
            "role": "user",
            "kind": "message",
            "content": "hello",
        }
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", related_conversation_records=records)
    assert ctx["related_conversation_records"] == records


def test_duration_class_amber() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 15000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-amber"


def test_duration_class_slate() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 5000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-slate"


def test_duration_class_emerald() -> None:
    trace = _make_trace()
    trace["timing_ms"] = 1000
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert ctx["trace"]["duration_class"] == "cu-badge-emerald"


def test_raw_metadata_keeps_view_detail_contract() -> None:
    trace = _make_trace()
    trace["metadata"]["project_config"] = {"graph": {"planner": {"nodes": ["planner"]}}}
    trace["metadata"]["tenant_id"] = "sample_project"

    ctx = build_trace_detail_context(trace, "trace-abc-123")
    raw = ctx["trace"]["raw_metadata"]

    assert raw["project_config"] == {"graph": {"planner": {"nodes": ["planner"]}}}
    assert raw["tenant_id"] == "sample_project"
    assert "steps" not in raw
    assert "model_key" not in raw


def test_execution_trace_uses_authoritative_usage_without_estimation() -> None:
    trace = _make_execution_trace()
    steps = trace["steps"]
    assert isinstance(steps, list)
    steps[0]["usage"] = {
        "input_tokens": 99,
        "output_tokens": 88,
        "cost_micros": 999_999,
        "provider_details": {
            "schema_id": "openai.responses.usage/v1",
            "values": {"openai.cached_input_tokens": 7},
        },
    }

    ctx = build_trace_detail_context(trace, "trace-v1")

    assert ctx["cost_usd"] == 0.000321
    assert ctx["trace"]["cost_usd"] == 0.000321
    assert ctx["trace"]["total_tokens"] == 17
    assert ctx["trace"]["total_usd"] == 0.000321
    rendered_steps = ctx["trace"]["nested_steps"]
    assert rendered_steps[0]["tokens_in"] == 99
    assert rendered_steps[0]["tokens_out"] == 88
    assert rendered_steps[0]["cost_usd"] == 0.999999
    assert rendered_steps[0]["provider_usage_details"] == {
        "schema_id": "openai.responses.usage/v1",
        "values": {"openai.cached_input_tokens": 7},
    }
    guidance = rendered_steps[0]["guidance_evidence"]
    assert guidance["outcome"] == "applied_once"
    assert "content" not in guidance


def test_trace_v5_renders_router_censor_control_step_without_payload_content() -> None:
    trace = _make_execution_trace()
    trace["trace_schema_version"] = "contextunity.execution-trace/v5"
    trace["token_usage"] = {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0}
    trace["steps"] = [
        {
            "sequence": 0,
            "attempt_id": "10000000-0000-4000-8000-000000000009",
            "kind": "control",
            "name": "router_censor",
            "status": "succeeded",
            "duration_ms": 0,
            "usage": {"input_tokens": 0, "output_tokens": 0, "cost_micros": 0},
            "control_action": "request_replan",
            "control_reason": "stagnation_low_q_repeated_fault",
            "evidence_refs": ["policy:" + "a" * 64, "verifier:node:verifier"],
            "replan_request": {
                "run_id": "20000000-0000-4000-8000-000000000001",
                "reason": "stagnation_low_q_repeated_fault",
                "verifier_ref": "node:verifier",
                "policy_digest": "a" * 64,
                "stalled_task_ids": ["worker"],
                "remaining_node_attempts": 2,
                "fault_refs": ["30000000-0000-4000-8000-000000000001"],
            },
        }
    ]

    ctx = build_trace_detail_context(trace, "trace-v5")

    step = ctx["trace"]["nested_steps"][0]
    assert step["type"] == "control"
    assert step["control_action"] == "request_replan"
    assert step["control_reason"] == "stagnation_low_q_repeated_fault"
    assert step["replan_request"]["stalled_task_ids"] == ["worker"]
    assert "payload" not in step["replan_request"]
    assert "prompt" not in step
    assert ctx["cost_usd"] == 0.0


def test_execution_trace_uses_only_bounded_prompt_evidence() -> None:
    ctx = build_trace_detail_context(_make_execution_trace(), "trace-v1")
    flow = json.loads(ctx["messages_flow_json"])

    assert ctx["trace"]["user_prompt"] == USER_PROMPT_REDACTED_PREVIEW
    assert ctx["trace"]["raw_metadata"] == {}
    assert all("forbidden" not in item["content"] for item in flow)
    assert flow[1]["prompt_ref"] == "prompts/planner.yaml"
    assert flow[1]["prompt_version"] == "sha256:abc"
    assert flow[1]["lookup_status"] == "lookup_required"


@pytest.mark.parametrize(
    "unsafe_preview",
    [
        "Patient Oleksii lives at 10 Main Street and has HIV.",
        "Call +380 67 123 45 67",
        "arbitrary free-form user content",
    ],
)
def test_execution_trace_fail_closes_untrusted_user_preview(unsafe_preview: str) -> None:
    trace = _make_execution_trace()
    prompt_evidence = trace["prompt_evidence"]
    assert isinstance(prompt_evidence, list)
    first = prompt_evidence[0]
    assert isinstance(first, dict)
    first["redacted_preview"] = unsafe_preview

    ctx = build_trace_detail_context(trace, "trace-v1")
    flow = json.loads(ctx["messages_flow_json"])

    assert ctx["trace"]["user_prompt"] == USER_PROMPT_REDACTED_PREVIEW
    assert flow[0]["content"] == USER_PROMPT_REDACTED_PREVIEW
    assert unsafe_preview not in json.dumps(ctx)


def test_execution_trace_does_not_fall_back_to_tool_args_for_prompt() -> None:
    trace = _make_execution_trace()
    trace["prompt_evidence"] = []

    ctx = build_trace_detail_context(trace, "trace-v1")
    flow = json.loads(ctx["messages_flow_json"])

    assert ctx["trace"]["user_prompt"] == ""
    assert "forbidden raw prompt" not in json.dumps(flow)


# ---------------------------------------------------------------------------
# Async test: builders.trace_detail_context with FakeClient
# ---------------------------------------------------------------------------


async def test_builders_trace_detail_with_fake_client() -> None:
    trace = _make_trace()
    fake = FakeClient(trace)

    ctx = await trace_detail_context("trace-abc-123", client=fake)

    # active_nav must be "traces"
    assert ctx["active_nav"] == "traces"
    # trace must be enriched (has duration_class)
    assert "duration_class" in ctx["trace"], "trace not enriched — duration_class missing"
    # cost must be computed
    assert ctx["cost_usd"] > 0


async def test_system_prompt_authorized_lookup_shows_exact_owner_content() -> None:
    trace = _make_execution_trace()
    owner = FakePromptOwner(
        PromptLookupResult(
            "resolved",
            "prompts/planner.yaml",
            "sha256:abc",
            "full registered system prompt",
        )
    )

    ctx = await trace_detail_context("trace-v1", client=FakeClient(trace), prompt_owner=owner)
    flow = json.loads(ctx["messages_flow_json"])

    assert owner.calls == [("tenant-a", "project-1", "prompts/planner.yaml", "sha256:abc")]
    assert flow[1]["lookup_status"] == "resolved"
    assert flow[1]["content"] == "full registered system prompt"


async def test_system_prompt_denial_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = FakePromptOwner(
        PromptLookupResult("unauthorized", "prompts/planner.yaml", "sha256:abc")
    )

    ctx = await trace_detail_context("trace-v1", client=FakeClient(trace), prompt_owner=owner)
    flow = json.loads(ctx["messages_flow_json"])

    assert flow[1]["lookup_status"] == "unauthorized"
    assert flow[1]["content"] == "registered system prompt"


async def test_system_prompt_unavailable_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = FakePromptOwner(
        PromptLookupResult("unavailable", "prompts/planner.yaml", "sha256:abc"),
        raises=True,
    )

    ctx = await trace_detail_context("trace-v1", client=FakeClient(trace), prompt_owner=owner)
    flow = json.loads(ctx["messages_flow_json"])

    assert flow[1]["lookup_status"] == "unavailable"
    assert flow[1]["content"] == "registered system prompt"


async def test_system_prompt_version_mismatch_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = FakePromptOwner(
        PromptLookupResult("version_mismatch", "prompts/planner.yaml", "sha256:abc")
    )

    ctx = await trace_detail_context("trace-v1", client=FakeClient(trace), prompt_owner=owner)
    flow = json.loads(ctx["messages_flow_json"])

    assert flow[1]["lookup_status"] == "version_mismatch"
    assert flow[1]["content"] == "registered system prompt"
    assert "forbidden raw prompt" not in json.dumps(flow)


def test_trace_v4_projects_authorized_model_io_detail_without_storage_metadata() -> None:
    trace = _make_execution_trace()
    trace["trace_schema_version"] = "contextunity.execution-trace/v4"
    artifact_id = "77777777-7777-4777-8777-777777777777"
    trace["steps"][0]["artifact_ref"] = {
        "artifact_id": artifact_id,
        "capture_state": "captured",
        "storage_state": "hot",
    }
    detail = {
        "artifact_id": artifact_id,
        "storage_state": "hot",
        "content": {
            "content_schema": "contextunity.model-io-content/v1",
            "request_parts": [{"channel": "user", "content": "hello"}],
            "response_parts": [{"channel": "assistant", "content": "world"}],
            "provider_status": "succeeded",
        },
    }

    ctx = build_trace_detail_context(
        trace,
        "trace-v1",
        artifact_details={artifact_id: detail},
    )
    nested = ctx["trace"]["nested_steps"]

    assert nested[0]["artifact_capture_state"] == "captured"
    assert nested[0]["model_io_detail"]["request_parts"][0]["content"] == "hello"
    assert "hello" in nested[0]["model_io_request_json"]
    assert "world" in nested[0]["model_io_response_json"]
    assert "protected_envelope" not in json.dumps(ctx)
    assert "object_uri" not in json.dumps(ctx)


async def test_trace_detail_reads_artifact_with_ref_identity_without_project_metadata() -> None:
    trace = _make_execution_trace()
    trace.pop("project_id")
    trace["metadata"].pop("project_id", None)
    artifact_id = "40000000-0000-4000-8000-000000000004"
    trace["steps"][0]["artifact_ref"] = {
        "artifact_id": artifact_id,
        "identity": {
            "tenant_id": "tenant-a",
            "project_id": "project-1",
        },
    }
    client = FakeClient(trace)

    await trace_detail_context("trace-v1", client=client)

    assert client.artifact_calls == [("tenant-a", "project-1", artifact_id)]


async def test_trace_detail_rejects_artifact_ref_project_mismatch_without_read() -> None:
    trace = _make_execution_trace()
    artifact_id = "40000000-0000-4000-8000-000000000004"
    trace["steps"][0]["artifact_ref"] = {
        "artifact_id": artifact_id,
        "identity": {
            "tenant_id": "tenant-a",
            "project_id": "project-other",
        },
    }
    client = FakeClient(trace)

    context = await trace_detail_context("trace-v1", client=client)

    assert client.artifact_calls == []
    step = context["trace"]["nested_steps"][0]
    assert "model_io_detail" not in step
