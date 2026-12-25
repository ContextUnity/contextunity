"""BrainAdminClient bearer forwarding, preflight filters and fail-closed auth over real gRPC."""

from __future__ import annotations

import pytest
from contextunity.core.sdk.payload import get_json_dict_list
from contextunity.core.sdk.responses import TraceRecord

from tests.integration_inproc.forge.recording_brain_servicer import RecordingBrainAdminServicer, RpcEvent

pytestmark = [pytest.mark.integration, pytest.mark.inproc]

_TRACE: TraceRecord = {
    "id": "trace-1",
    "agent_id": "agent-1",
    "terminal_status": "succeeded",
}
_ADMITTED_SEARCH = RpcEvent(
    "AdminSearchTraces",
    {
        "tenant_id": "sample_project",
        "graph_name": "support",
        "user_id": "operator-1",
        "session_id": "session-1",
        "status": "succeeded",
        "limit": 17,
        "offset": 23,
    },
    ["sdk:brain_admin_client:adminsearchtraces"],
)


@pytest.mark.asyncio
async def test_list_tenants_forwards_resolved_operator_bearer_over_real_grpc(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """The public client forwards its resolved bearer over a real unary transport."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"ListTenants": [{"tenants": [{"id": "sample_project", "trace_count": 5}]}]})
    async with BrainAdminClient(host=address) as client:
        assert await client.list_tenants() == [{"id": "sample_project", "trace_count": 5}]

    assert servicer.events == [RpcEvent("ListTenants", {}, ["sdk:brain_admin_client:listtenants"])]
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"]


@pytest.mark.asyncio
async def test_admin_search_forwards_payload_and_rejects_unsupported_filters_preflight(
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    resolved_operator_bearer: None,
) -> None:
    """Unsupported filters fail before transport; valid status reaches it canonically."""
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    servicer.queue_responses({"AdminSearchTraces": [{"traces": [_TRACE], "total": 1}]})
    async with BrainAdminClient(host=address) as client:
        with pytest.raises(ValueError, match="service filter is unsupported"):
            await client.admin_search_traces(tenant_id="acme", service="router")
        with pytest.raises(ValueError, match="terminal Trace status"):
            await client.admin_search_traces(tenant_id="acme", status="unknown")
        with pytest.raises(ValueError, match="terminal Trace status"):
            await client.admin_search_traces(tenant_id="acme", status="")
        result = await client.admin_search_traces(
            tenant_id="sample_project",
            graph_name="support",
            user_id="operator-1",
            session_id="session-1",
            status="succeeded",
            limit=17,
            offset=23,
        )

    assert servicer.events == [_ADMITTED_SEARCH]
    assert servicer.authorizations == ["Bearer resolved-operator-bearer"]
    assert get_json_dict_list(result, "traces") == [_TRACE]
    assert result["total"] == 1


@pytest.mark.parametrize("operator_bearer", [None, ""], ids=["missing", "empty"])
@pytest.mark.asyncio
async def test_list_tenants_without_usable_operator_bearer_fails_closed(
    monkeypatch: pytest.MonkeyPatch,
    brain_admin_grpc_server: tuple[str, RecordingBrainAdminServicer],
    operator_bearer: str | None,
) -> None:
    """A missing or empty bearer fails closed before a real gRPC request exists."""
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.forge.data.brain_admin_client import BrainAdminClient

    address, servicer = brain_admin_grpc_server
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    if operator_bearer is None:
        monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)
    else:
        monkeypatch.setenv("CU_FORGE_BOOTSTRAP_BEARER", operator_bearer)
    async with BrainAdminClient(host=address) as client:
        with pytest.raises(ConfigurationError, match="requires CU_FORGE_BOOTSTRAP_BEARER"):
            await client.list_tenants()

    assert servicer.events == []
    assert servicer.authorizations == []
