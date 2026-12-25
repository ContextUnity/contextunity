"""BrainAdminClient unary reads decode present and default values over real gRPC."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from contextunity.core.narrowing import as_json_dict, as_json_dict_list
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list
from contextunity.core.types import ContextUnitPayload, JsonDict

from tests.integration_inproc.forge.recording_brain_servicer import RecordingBrainAdminServicer

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_ANALYTICS: JsonDict = {
    "total_traces": 100,
    "tool_usage": {"search": 40, "write": 20},
    "traces_per_hour": [{"hour": "14:00", "count": 5}],
    "total_cost": 1.23,
}
_DECODING_RESPONSES: dict[str, Sequence[ContextUnitPayload]] = {
    "AdminGetFilterOptions": [
        {
            "filter_options": {
                "agent_ids": ["agent-1"],
                "tenant_ids": ["sample_project"],
                "graph_names": ["my_graph"],
                "user_ids": ["u1"],
            }
        },
        {},
    ],
    "AdminGetSessionTraces": [
        {
            "traces": [
                {"id": "t1", "session_id": "sess-1", "tenant_id": "sample_project"},
                {"id": "t2", "session_id": "sess-1", "tenant_id": "sample_project"},
            ]
        },
        {},
    ],
    "AdminGetCells": [
        {
            "nodes": [
                {
                    "id": "n1",
                    "cell_kind": "concept",
                    "title": "Test",
                    "tenant_id": "sample_project",
                }
            ]
        },
        {},
    ],
    "AdminGetAnalyticsSummary": [{"analytics": _ANALYTICS}, {}],
}
_DECODING_REQUESTS = [
    {"tenant_id": "sample_project"},
    {},
    {"session_id": "sess-1", "tenant_id": "sample_project"},
    {"session_id": "sess-x"},
    {"limit": 50, "tenant_id": "sample_project", "kind": "concept"},
    {"limit": 50},
    {"tenant_id": "sample_project", "hours": 48},
    {},
]
_TRACE_RESPONSE: ContextUnitPayload = {"trace": {"id": "trace-1", "tenant_id": "sample_project", "status": "succeeded"}}
_ANALYTICS_RESPONSE: ContextUnitPayload = {"analytics": {"total_traces": 4, "period_hours": 24}}
_LAYER_STATS_RESPONSE: ContextUnitPayload = {"layer_stats": {"conversation_records": {"count": 3}}}
_ARTIFACT: ContextUnitPayload = {
    "artifact_id": "artifact-1",
    "content": "redacted trace payload",
    "content_type": "application/json",
}
_DETAIL_RESPONSES: dict[str, Sequence[ContextUnitPayload]] = {
    "AdminGetTraceDetails": [_TRACE_RESPONSE, {}],
    "AdminGetSystemAnalytics": [_ANALYTICS_RESPONSE, {}],
    "AdminGetMemoryLayerStats": [_LAYER_STATS_RESPONSE, {}],
    "GetExecutionTraceArtifact": [_ARTIFACT],
}
_DETAIL_REQUESTS = [
    {"trace_id": "trace-1", "tenant_id": "sample_project"},
    {"trace_id": "missing-trace"},
    {"tenant_id": "sample_project", "hours": 24},
    {},
    {"tenant_id": "sample_project", "layer": "conversation_records"},
    {},
    {
        "tenant_id": "sample_project",
        "project_id": "project-1",
        "user_id": "operator-1",
        "artifact_id": "artifact-1",
    },
]


@pytest.mark.asyncio
async def test_admin_payload_decoding_preserves_present_and_default_values(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Unary admin calls decode typed values and retain their public defaults."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses(_DECODING_RESPONSES)
    async with BrainAdminClient(host=address) as client:
        filter_options = await client.get_filter_options(tenant_id="sample_project")
        default_filter_options = await client.get_filter_options()
        session_traces = await client.get_session_traces("sess-1", tenant_id="sample_project")
        default_session_traces = await client.get_session_traces("sess-x")
        cells = await client.get_cells(tenant_id="sample_project", kind="concept")
        default_cells = await client.get_cells()
        summary = await client.get_analytics_summary(tenant_id="sample_project", hours=48)
        default_summary = await client.get_analytics_summary()

    assert get_json_dict({"filter_options": filter_options}, "filter_options")["agent_ids"] == ["agent-1"]
    assert default_filter_options == {}
    assert as_json_dict_list(session_traces)[0]["id"] == "t1"
    assert default_session_traces == []
    assert as_json_dict(cells[0])["id"] == "n1"
    assert default_cells == []
    assert summary["total_traces"] == 100
    assert get_json_dict(summary, "tool_usage")["search"] == 40
    assert get_json_dict_list(summary, "traces_per_hour")[0]["hour"] == "14:00"
    assert summary["total_cost"] == 1.23
    assert default_summary == {}
    assert [event.payload for event in servicer.events] == _DECODING_REQUESTS


@pytest.mark.asyncio
async def test_admin_detail_analytics_memory_and_artifact_reads_use_generated_service_surface(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """All remaining public unary reads preserve payloads and empty-result defaults."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses(_DETAIL_RESPONSES)
    async with BrainAdminClient(host=address) as client:
        trace_detail = await client.admin_get_trace_details("trace-1", tenant_id="sample_project")
        missing_trace_detail = await client.admin_get_trace_details("missing-trace")
        system_analytics = await client.admin_get_system_analytics(tenant_id="sample_project", hours=24)
        default_system_analytics = await client.admin_get_system_analytics()
        memory_stats = await client.admin_get_memory_layer_stats(
            tenant_id="sample_project", layer="conversation_records"
        )
        default_memory_stats = await client.admin_get_memory_layer_stats()
        trace_artifact = await client.get_execution_trace_artifact(
            tenant_id="sample_project",
            project_id="project-1",
            user_id="operator-1",
            artifact_id="artifact-1",
        )

    assert trace_detail == get_json_dict(_TRACE_RESPONSE, "trace")
    assert missing_trace_detail is None
    assert system_analytics == get_json_dict(_ANALYTICS_RESPONSE, "analytics")
    assert default_system_analytics == {}
    assert memory_stats == get_json_dict(_LAYER_STATS_RESPONSE, "layer_stats")
    assert default_memory_stats == {}
    assert trace_artifact == _ARTIFACT
    assert [event.payload for event in servicer.events] == _DETAIL_REQUESTS
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"] * 7
