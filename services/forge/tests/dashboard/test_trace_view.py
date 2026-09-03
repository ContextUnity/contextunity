"""Tests for trace_view.build_trace_detail_context and builders.trace_detail_context."""

from __future__ import annotations

import json
from collections.abc import Mapping
from html import unescape

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.sdk.agentic_guidance import (
    AGENTIC_GUIDANCE_POLICY_V1_DIGEST,
    trusted_agentic_guidance_artifact_v1,
)
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.types import JsonDict

from contextunity.forge.dashboard.pages.builders import trace_detail_context
from contextunity.forge.dashboard.pages.trace_view import build_trace_detail_context
from contextunity.forge.data.brain_admin_client import BrainAdminClient
from contextunity.forge.data.prompt_owner_client import PromptLookupResult

_GUIDANCE_RELEASE_ID = "2026.07.1"
_GUIDANCE_ARTIFACT_VERSION, _GUIDANCE_CONTENT_DIGEST = trusted_agentic_guidance_artifact_v1(
    _GUIDANCE_RELEASE_ID
)
_EMPTY_RAW_METADATA: JsonDict = {}
_V7_RAW_METADATA: JsonDict = {"user_query": "forbidden metadata prompt"}
_EXECUTION_SCHEMA_SEMANTICS: list[tuple[str, int, float, JsonDict]] = [
    ("contextunity.execution-trace/v1", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v2", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v3", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v4", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v5", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v6", 17, 0.000321, _EMPTY_RAW_METADATA),
    ("contextunity.execution-trace/v7", 0, 0.0, _V7_RAW_METADATA),
]

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_trace() -> JsonDict:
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


def _make_execution_trace() -> JsonDict:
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


def _trace_view(context: Mapping[str, object]) -> JsonDict:
    return as_json_dict(context["trace"])


class TraceBrainAdminClient(BrainAdminClient):
    """Typed Brain client seam that returns one canonical trace payload."""

    def __init__(self, trace: JsonDict) -> None:
        super().__init__(host="localhost:1")
        self.trace = trace
        self.artifact_calls: list[tuple[str, str, str]] = []

    async def admin_get_trace_details(
        self, trace_id: str, *, tenant_id: str | None = None
    ) -> JsonDict:
        return self.trace

    async def query_conversation_history(self, **_: object) -> list[JsonDict]:
        return []

    async def get_session_traces(self, session_id: str, **_: object) -> list[JsonDict]:
        return []

    async def get_cells(self, **_: object) -> list[JsonDict]:
        return []

    async def get_execution_trace_artifact(
        self,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
    ) -> JsonDict:
        self.artifact_calls.append((tenant_id, project_id, artifact_id))
        return {"artifact_id": artifact_id, "storage_state": "hot"}

    async def close(self) -> None:
        pass


class TracePromptOwner:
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
    trace["token_usage"] = {}
    metadata = as_json_dict(trace["metadata"])
    metadata["steps"] = [{"is_group": True, "cumulative_tokens": 500, "children": []}]
    session: list[JsonDict] = [
        {"id": "trace-abc-123", "timing_ms": 100, "created_at": "2026-01-01T00:00:00"},
        {"id": "other-trace-id", "timing_ms": 200, "created_at": "2026-01-01T00:01:00"},
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", session_traces=session)
    rows = ctx["session_traces"]
    view = _trace_view(ctx)
    assert rows[0]["short_id"] == "trace-abc-12…"
    assert rows[0]["is_current"] is True
    assert rows[1]["is_current"] is False
    assert view["tokens_display"] == "500"
    assert as_json_dict(view["token_usage"]) == {"total_tokens": 500}


def test_trace_detail_template_renders_trace_derived_journey_and_links() -> None:
    from contextunity.forge.dashboard.jinja_env import make_jinja_env
    from contextunity.forge.dashboard.json_convert import to_json_object

    trace = _make_trace()
    trace["tenant_id"] = "tenant&one"
    steps = as_json_dict_list(as_json_dict(trace["metadata"])["steps"])
    steps[0]["node"] = "planner <primary>"
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    template_ctx = to_json_object({k: v for k, v in ctx.items() if k not in {"active_nav"}})

    class _Req:
        def url_for(self, name: str, **kwargs: object) -> str:
            _ = kwargs
            return {
                "agents_list": "/agents/",
                "debug_cases": "/debug-cases/",
                "trace_detail": "/traces/trace/",
                "traces_search": "/traces/",
            }[name]

    env = make_jinja_env()
    tpl = env.get_template("dashboard/grid_templates/trace_detail_body.html")
    html = tpl.render(request=_Req(), **template_ctx)

    assert "Graph Journey" in html
    assert "2 steps" in html
    assert "planner &lt;primary&gt;" in html
    assert 'data-step-tool="sql_query"' in html
    assert "No tool calls recorded" not in html
    assert 'href="/traces/"' in html
    assert "trace_id:trace-abc-123" in html
    assert "Related DebugCases" in html
    assert "tenant_id=tenant%26one&trace_id=trace-abc-123" in unescape(html)


def test_pii_masking_enabled_from_provenance() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    assert _trace_view(ctx)["pii_masking_enabled"] is True


def test_messages_flow_json_non_empty_and_has_assistant() -> None:
    trace = _make_trace()
    ctx = build_trace_detail_context(trace, "trace-abc-123")
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))
    assert len(flow) >= 2
    roles = [m.get("role") for m in flow]
    assert "assistant" in roles, f"No assistant message found; roles={roles}"


def test_none_trace_returns_empty_shell() -> None:
    ctx = build_trace_detail_context(None, "x")
    assert ctx["messages_flow_json"] == "[]"
    assert ctx["graph_info_json"] == "{}"
    assert ctx["cost_usd"] == 0.0
    assert ctx["trace"] is None

    empty_ctx = build_trace_detail_context({"token_usage": {}, "metadata": {}}, "empty")
    empty_view = _trace_view(empty_ctx)
    assert empty_view["token_usage"] == {}
    assert empty_view["tokens_display"] == ""
    assert empty_view["tokens_detail"] == ""
    assert empty_view["total_tokens"] == 0


def test_conversation_records_remain_canonical() -> None:
    trace = _make_trace()
    records: list[JsonDict] = [
        {
            "record_id": "11111111-1111-4111-8111-111111111111",
            "role": "user",
            "kind": "message",
            "content": "hello",
        }
    ]
    ctx = build_trace_detail_context(trace, "trace-abc-123", related_conversation_records=records)
    assert ctx["related_conversation_records"] == records


def test_raw_metadata_keeps_view_detail_contract() -> None:
    trace = _make_trace()
    metadata = as_json_dict(trace["metadata"])
    metadata["project_config"] = {"graph": {"planner": {"nodes": ["planner"]}}}
    metadata["tenant_id"] = "sample_project"

    ctx = build_trace_detail_context(trace, "trace-abc-123")
    raw = as_json_dict(_trace_view(ctx)["raw_metadata"])

    assert raw["project_config"] == {"graph": {"planner": {"nodes": ["planner"]}}}
    assert raw["tenant_id"] == "sample_project"
    assert "steps" not in raw
    assert "model_key" not in raw


def test_execution_trace_uses_authoritative_usage_without_estimation() -> None:
    trace = _make_execution_trace()
    steps = as_json_dict_list(trace["steps"])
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
    view = _trace_view(ctx)
    assert view["cost_usd"] == 0.000321
    assert view["total_tokens"] == 17
    assert view["total_usd"] == 0.000321
    rendered_steps = as_json_dict_list(view["nested_steps"])
    assert rendered_steps[0]["tokens_in"] == 99
    assert rendered_steps[0]["tokens_out"] == 88
    assert rendered_steps[0]["cost_usd"] == 0.999999
    assert rendered_steps[0]["provider_usage_details"] == {
        "schema_id": "openai.responses.usage/v1",
        "values": {"openai.cached_input_tokens": 7},
    }
    guidance = as_json_dict(rendered_steps[0]["guidance_evidence"])
    assert guidance["outcome"] == "applied_once"
    assert "content" not in guidance


async def test_trace_detail_v6_uses_execution_privacy_and_authoritative_root_usage() -> None:
    trace = _make_execution_trace()
    trace["id"] = "trace-v6"
    trace["trace_schema_version"] = "contextunity.execution-trace/v6"
    trace["metadata"] = {
        "user_query": "forbidden metadata prompt",
        "steps": [{"tool_args": {"prompt": "forbidden raw prompt"}}],
    }
    steps = as_json_dict_list(trace["steps"])
    steps[0]["usage"] = {
        "input_tokens": 99,
        "output_tokens": 88,
        "cost_micros": 999_999,
    }

    context = await trace_detail_context(
        "trace-v6",
        client=TraceBrainAdminClient(trace),
        prompt_owner=TracePromptOwner(
            PromptLookupResult("unavailable", "prompts/planner.yaml", "sha256:abc")
        ),
    )
    view = _trace_view(context)
    flow = as_json_dict_list(json.loads(context["messages_flow_json"]))

    assert context["cost_usd"] == 0.000321
    assert view["total_tokens"] == 17
    assert view["total_usd"] == 0.000321
    rendered_step = as_json_dict_list(view["nested_steps"])[0]
    assert rendered_step["tokens_in"] == 99
    assert rendered_step["tokens_out"] == 88
    assert rendered_step["cost_usd"] == 0.999999
    assert view["raw_metadata"] == {}
    assert view["user_prompt"] == USER_PROMPT_REDACTED_PREVIEW
    assert flow[0]["content"] == USER_PROMPT_REDACTED_PREVIEW
    serialized_flow = json.dumps(flow)
    assert "forbidden metadata prompt" not in serialized_flow
    assert "forbidden raw prompt" not in serialized_flow


@pytest.mark.parametrize(
    ("version", "expected_tokens", "expected_cost_usd", "expected_raw_metadata"),
    _EXECUTION_SCHEMA_SEMANTICS,
)
async def test_trace_detail_execution_version_boundary_uses_known_schema_semantics(
    version: str,
    expected_tokens: int,
    expected_cost_usd: float,
    expected_raw_metadata: JsonDict,
) -> None:
    trace = _make_execution_trace()
    trace["id"] = f"trace-{version.rsplit('/', maxsplit=1)[-1]}"
    trace["trace_schema_version"] = version
    steps = as_json_dict_list(trace["steps"])
    steps[0]["usage"] = {
        "input_tokens": 99,
        "output_tokens": 88,
        "cost_micros": 999_999,
    }

    context = await trace_detail_context(
        trace["id"],
        client=TraceBrainAdminClient(trace),
        prompt_owner=TracePromptOwner(
            PromptLookupResult("unavailable", "prompts/planner.yaml", "sha256:abc")
        ),
    )
    view = _trace_view(context)

    assert context["cost_usd"] == expected_cost_usd
    assert view["total_tokens"] == expected_tokens
    assert view["total_usd"] == expected_cost_usd
    assert view["raw_metadata"] == expected_raw_metadata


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

    step = as_json_dict_list(_trace_view(ctx)["nested_steps"])[0]
    assert step["type"] == "control"
    assert step["control_action"] == "request_replan"
    assert step["control_reason"] == "stagnation_low_q_repeated_fault"
    replan_request = as_json_dict(step["replan_request"])
    assert replan_request["stalled_task_ids"] == ["worker"]
    assert "payload" not in replan_request
    assert "prompt" not in step
    assert ctx["cost_usd"] == 0.0


def test_execution_trace_uses_only_bounded_prompt_evidence() -> None:
    ctx = build_trace_detail_context(_make_execution_trace(), "trace-v1")
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    view = _trace_view(ctx)
    assert view["user_prompt"] == USER_PROMPT_REDACTED_PREVIEW
    assert view["raw_metadata"] == {}
    assert all("forbidden" not in json.dumps(item) for item in flow)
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
    prompt_evidence = as_json_dict_list(trace["prompt_evidence"])
    first = prompt_evidence[0]
    first["redacted_preview"] = unsafe_preview

    ctx = build_trace_detail_context(trace, "trace-v1")
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert _trace_view(ctx)["user_prompt"] == USER_PROMPT_REDACTED_PREVIEW
    assert flow[0]["content"] == USER_PROMPT_REDACTED_PREVIEW
    assert unsafe_preview not in json.dumps(ctx)


def test_execution_trace_does_not_fall_back_to_tool_args_for_prompt() -> None:
    trace = _make_execution_trace()
    trace["prompt_evidence"] = []

    ctx = build_trace_detail_context(trace, "trace-v1")
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert _trace_view(ctx)["user_prompt"] == ""
    assert "forbidden raw prompt" not in json.dumps(flow)


async def test_system_prompt_authorized_lookup_shows_exact_owner_content() -> None:
    trace = _make_execution_trace()
    owner = TracePromptOwner(
        PromptLookupResult(
            "resolved",
            "prompts/planner.yaml",
            "sha256:abc",
            "full registered system prompt",
        )
    )

    ctx = await trace_detail_context(
        "trace-v1", client=TraceBrainAdminClient(trace), prompt_owner=owner
    )
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert owner.calls == [("tenant-a", "project-1", "prompts/planner.yaml", "sha256:abc")]
    assert flow[1]["lookup_status"] == "resolved"
    assert flow[1]["content"] == "full registered system prompt"


async def test_system_prompt_denial_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = TracePromptOwner(
        PromptLookupResult("unauthorized", "prompts/planner.yaml", "sha256:abc")
    )

    ctx = await trace_detail_context(
        "trace-v1", client=TraceBrainAdminClient(trace), prompt_owner=owner
    )
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert flow[1]["lookup_status"] == "unauthorized"
    assert flow[1]["content"] == "registered system prompt"


async def test_system_prompt_unavailable_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = TracePromptOwner(
        PromptLookupResult("unavailable", "prompts/planner.yaml", "sha256:abc"),
        raises=True,
    )

    ctx = await trace_detail_context(
        "trace-v1", client=TraceBrainAdminClient(trace), prompt_owner=owner
    )
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert flow[1]["lookup_status"] == "unavailable"
    assert flow[1]["content"] == "registered system prompt"


async def test_system_prompt_version_mismatch_keeps_bounded_preview() -> None:
    trace = _make_execution_trace()
    owner = TracePromptOwner(
        PromptLookupResult("version_mismatch", "prompts/planner.yaml", "sha256:abc")
    )

    ctx = await trace_detail_context(
        "trace-v1", client=TraceBrainAdminClient(trace), prompt_owner=owner
    )
    flow = as_json_dict_list(json.loads(ctx["messages_flow_json"]))

    assert flow[1]["lookup_status"] == "version_mismatch"
    assert flow[1]["content"] == "registered system prompt"
    assert "forbidden raw prompt" not in json.dumps(flow)


def test_trace_v4_projects_authorized_model_io_detail_without_storage_metadata() -> None:
    trace = _make_execution_trace()
    trace["trace_schema_version"] = "contextunity.execution-trace/v4"
    artifact_id = "77777777-7777-4777-8777-777777777777"
    steps = as_json_dict_list(trace["steps"])
    steps[0]["artifact_ref"] = {
        "artifact_id": artifact_id,
        "capture_state": "captured",
        "storage_state": "hot",
    }
    detail: JsonDict = {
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
    nested = as_json_dict_list(_trace_view(ctx)["nested_steps"])

    assert nested[0]["artifact_capture_state"] == "captured"
    model_io_detail = as_json_dict(nested[0]["model_io_detail"])
    request_parts = as_json_dict_list(model_io_detail["request_parts"])
    assert request_parts[0]["content"] == "hello"
    assert "hello" in str(nested[0]["model_io_request_json"])
    assert "world" in str(nested[0]["model_io_response_json"])
    assert "protected_envelope" not in json.dumps(ctx)
    assert "object_uri" not in json.dumps(ctx)


async def test_trace_detail_rejects_artifact_ref_project_mismatch_without_read() -> None:
    trace = _make_execution_trace()
    artifact_id = "40000000-0000-4000-8000-000000000004"
    steps = as_json_dict_list(trace["steps"])
    steps[0]["artifact_ref"] = {
        "artifact_id": artifact_id,
        "identity": {
            "tenant_id": "tenant-a",
            "project_id": "project-other",
        },
    }
    client = TraceBrainAdminClient(trace)

    context = await trace_detail_context("trace-v1", client=client)

    assert client.artifact_calls == []
    step = as_json_dict_list(_trace_view(context)["nested_steps"])[0]
    assert "model_io_detail" not in step
