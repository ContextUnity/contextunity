"""BrainAdminClient conversation-history and DebugCase reads over real gRPC."""

from __future__ import annotations

from uuid import UUID

import pytest
from contextunity.core.sdk.payload import get_json_dict_list
from contextunity.core.types import ContextUnitPayload, JsonDict
from contextunity.core.udb import DebugCaseQuery

from tests.integration_inproc.forge.recording_brain_servicer import RecordingBrainAdminServicer, RpcEvent

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_TRACE_ID = "22222222-2222-4222-8222-222222222222"
_RECORD: ContextUnitPayload = {
    "record_id": "11111111-1111-4111-8111-111111111111",
    "tenant_id": "sample_project",
    "user_id": "u1",
    "session_id": None,
    "role": "user",
    "kind": "message",
    "content": "hello",
    "content_hash": "sha256:" + "a" * 64,
    "source_hash": "sha256:" + "b" * 64,
    "graph_run_id": None,
    "created_at": "2026-01-01T00:00:00Z",
    "metadata_version": 1,
    "idempotency_key": "test:1",
    "metadata": {},
}
_DEBUG_QUERY_WIRE: JsonDict = {
    "query": {
        "state": None,
        "minimum_fault_count": 1,
        "trace_id": _TRACE_ID,
        "graph_run_id": None,
        "limit": 5,
    },
}


@pytest.mark.asyncio
async def test_query_conversation_history_streams_strict_canonical_records(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Conversation history uses a real server stream and canonical record decoding."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"QueryConversationHistory": [_RECORD]})
    async with BrainAdminClient(host=address) as client:
        result = await client.query_conversation_history(tenant_id="sample_project", projection="recent", user_id="u1")

    assert get_json_dict_list({"records": result}, "records")[0]["record_id"] == _RECORD["record_id"]
    assert servicer.events == [
        RpcEvent(
            "QueryConversationHistory",
            {
                "tenant_id": "sample_project",
                "projection": "recent",
                "limit": 100,
                "offset": 0,
                "user_id": "u1",
            },
            ["sdk:brain_admin_client:queryconversationhistory"],
        )
    ]


def _detail_payload(case: ContextUnitPayload) -> ContextUnitPayload:
    return {
        "case": case,
        "occurrences": [
            {
                "occurrence_id": "33333333-3333-4333-8333-333333333333",
                "fault_code": "brain.search.unavailable",
                "trace_id": _TRACE_ID,
                "graph_run_id": None,
                "node_id": None,
                "step_id": None,
                "occurred_at": "2026-07-16T12:00:00Z",
            }
        ],
        "mitigations": [],
        "recoveries": [],
        "transitions": [],
    }


def _debug_requests(case_id: str) -> list[JsonDict]:
    query: JsonDict = {"tenant_id": "acme", **_DEBUG_QUERY_WIRE}
    return [
        {"tenant_id": "acme", "case_id": case_id},
        query,
        query,
        {"tenant_id": "acme", "case_id": case_id, "include_history": True, "history_limit": 20},
        {"tenant_id": "acme", "case_id": case_id, "include_history": True, "history_limit": 7},
    ]


def _debug_case_payload(*, case_id: str) -> ContextUnitPayload:
    """Return one valid DebugCase wire payload for typed client decoding."""
    return {
        "case_id": case_id,
        "tenant_id": "acme",
        "fingerprint_version": "contextunity.udb-fingerprint/v1",
        "fingerprint": "a" * 64,
        "fault_class": "upstream_fault",
        "operation_kind": "brain_search",
        "policy_version": "contextunity.error-evidence/v1",
        "comparison_key": {
            "tenant_id": "acme",
            "operation_kind": "brain_search",
            "subject_ref": "brain:search",
            "effect_ref": None,
            "capability_class": "brain:search",
        },
        "state": "open",
        "fault_count": 2,
        "success_count": 1,
        "q_error": 0.6,
        "case_revision": 3,
        "first_occurred_at": "2026-07-16T12:00:00Z",
        "last_occurred_at": "2026-07-16T12:01:00Z",
        "resolved_at": None,
    }


@pytest.mark.asyncio
async def test_debug_case_calls_stream_typed_models_and_default_history(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Debug reads preserve typed decoding, streaming, and default history bounds."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    case_id = "11111111-1111-4111-8111-111111111111"
    trace_id = UUID(_TRACE_ID)
    case = _debug_case_payload(case_id=case_id)
    detail = _detail_payload(case)
    address, servicer = brain_admin_grpc_server
    servicer.queue_responses(
        {
            "GetDebugCase": [{"case": case}, {"detail": detail}, {"detail": detail}],
            "QueryDebugCases": [{"case": case}],
            "QueryRecurringFaults": [{"case": case}],
        }
    )
    query = DebugCaseQuery(trace_id=trace_id, limit=5)
    async with BrainAdminClient(host=address) as client:
        fetched_case = await client.get_debug_case(tenant_id="acme", case_id=case_id)
        cases = await client.query_debug_cases(tenant_id="acme", query=query)
        recurring = await client.query_recurring_faults(tenant_id="acme", query=query)
        default_detail = await client.get_debug_case_detail(tenant_id="acme", case_id=case_id)
        override_detail = await client.get_debug_case_detail(tenant_id="acme", case_id=case_id, history_limit=7)

    assert fetched_case.tenant_id == "acme"
    assert fetched_case.fault_count == 2
    assert cases[0].case_id == recurring[0].case_id
    assert default_detail.occurrences[0].trace_id == trace_id
    assert override_detail.occurrences[0].trace_id == trace_id
    assert [event.payload for event in servicer.events] == _debug_requests(case_id)
