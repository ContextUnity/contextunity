from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from contextunity.core import contextunit_pb2
from contextunity.core.manifest.models import ContextUnityProject
from contextunity.core.sdk import ShieldClient, ZeroClient
from contextunity.core.sdk.bootstrap.api import _resolve_toolkits
from contextunity.core.sdk.clients import BrainClient
from contextunity.core.sdk.clients import RouterClient as ExportedRouterClient
from contextunity.core.sdk.clients import ShieldClient as ExportedShieldClient
from contextunity.core.sdk.clients import WorkerClient as ExportedWorkerClient
from contextunity.core.sdk.clients import ZeroClient as ExportedZeroClient
from contextunity.core.sdk.clients import router as router_module
from contextunity.core.sdk.clients.worker import WorkerClient
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.core.sdk.tools import ToolRegistry
from google.protobuf.json_format import MessageToDict


def test_sdk_exports_include_live_service_clients():
    assert BrainClient is not None
    assert ExportedRouterClient is not None
    assert ExportedWorkerClient is not None
    assert ExportedShieldClient is ShieldClient
    assert ExportedZeroClient is ZeroClient


@pytest.mark.asyncio
async def test_router_client_has_no_dead_execute_tool_wrapper():
    client = router_module.RouterClient.__new__(router_module.RouterClient)
    assert not hasattr(client, "execute_tool")


@pytest.mark.asyncio
async def test_router_execute_node_omits_tenant_id_in_payload():
    captured: dict[str, object] = {}

    class _Stub:
        async def ExecuteNode(self, req, metadata=None):
            captured["payload"] = MessageToDict(req.payload)
            return ContextUnit(payload={"ok": True}).to_protobuf(contextunit_pb2)

    client = router_module.RouterClient.__new__(router_module.RouterClient)
    client._stub = _Stub()
    client._get_metadata = lambda metadata=None: []

    router_module.contextunit_pb2 = contextunit_pb2

    result = await client.execute_node(
        graph_name="graph-a",
        node_name="node-a",
        state={"value": 1},
    )

    assert result == {"ok": True}
    assert captured["payload"] == {
        "graph_name": "graph-a",
        "node_name": "node-a",
        "state": {"value": 1.0},
    }


def test_router_execute_node_rejects_removed_tenant_id_kwarg():
    """Deprecated ``tenant_id`` kwarg has been removed from the SDK surface
    — callers attempting to pass it must fail loudly (SPOT enforcement)."""
    client = router_module.RouterClient.__new__(router_module.RouterClient)
    with pytest.raises(TypeError):
        client.execute_node(  # type: ignore[call-arg]
            graph_name="graph-a",
            node_name="node-a",
            state={},
            tenant_id="tenant-a",
        )


def test_sync_router_execute_node_omits_tenant_id_in_payload():
    captured: dict[str, object] = {}

    class _Stub:
        def ExecuteNode(self, req, metadata=None, timeout=None):
            captured["payload"] = MessageToDict(req.payload)
            return ContextUnit(payload={"ok": True}).to_protobuf(contextunit_pb2)

    client = router_module.SyncRouterClient.__new__(router_module.SyncRouterClient)
    client._stub = _Stub()
    client._get_metadata = lambda metadata=None: []

    router_module.contextunit_pb2 = contextunit_pb2

    result, _ = client.execute_node(
        graph_name="graph-a",
        node_name="node-a",
        state={"value": 1},
    )

    assert result == {"ok": True}
    assert captured["payload"] == {
        "graph_name": "graph-a",
        "node_name": "node-a",
        "state": {"value": 1.0},
    }


def test_worker_client_has_no_dead_local_mode():
    init_vars = WorkerClient.__init__.__code__.co_varnames
    assert "mode" not in init_vars


@pytest.mark.asyncio
async def test_worker_client_get_status_omits_tenant_id_payload():
    """SPOT: tenant flows via ContextToken, never in payload."""
    client = WorkerClient.__new__(WorkerClient)
    client._get_metadata = lambda: []
    client._stub = type(
        "_Stub",
        (),
        {
            "GetTaskStatus": AsyncMock(
                return_value=ContextUnit(payload={"status": "running"}).to_protobuf(contextunit_pb2)
            )
        },
    )()

    from contextunity.core.sdk.clients import worker as worker_module

    worker_module.contextunit_pb2 = contextunit_pb2

    result = await client.get_task_status("wf-123")
    assert result.payload["status"] == "running"

    sent_req = client._stub.GetTaskStatus.await_args.args[0]
    assert MessageToDict(sent_req.payload) == {"workflow_id": "wf-123"}


def test_worker_client_get_status_rejects_removed_tenant_id_kwarg():
    """Deprecated ``tenant_id`` positional/kwarg has been removed from the
    SDK — callers attempting to pass it must fail loudly."""
    client = WorkerClient.__new__(WorkerClient)
    with pytest.raises(TypeError):
        client.get_task_status("wf-123", "tenant-a")  # type: ignore[call-arg]


def test_toolkit_resolution_preserves_bidi_tool_path():
    ToolRegistry.clear()

    class ContractToolkit(FederatedToolkit):
        @tool()
        async def summarize(self, value: int) -> dict[str, object]:
            return {"value": value, "tenant": self.ctx.caller_tenant}

    manifest = ContextUnityProject.model_validate(
        {
            "apiVersion": "contextunity/v1alpha3",
            "kind": "ContextUnityProject",
            "project": {"id": "proj", "name": "Project", "tenant": "tenant-a"},
            "services": {"router": {"enabled": True}},
            "router": {
                "default_graph": "demo",
                "toolkits": ["ContractToolkit"],
                "graph": {"demo": {"template": "yaml:demo"}},
                "policy": {"ai_model_policy": {"default_ai_model": "openai/gpt-4o"}},
            },
        }
    )

    try:
        _resolve_toolkits(manifest)

        assert manifest.router is not None
        assert manifest.router.graph["demo"].federated_tools["summarize"].handler == "auto:toolkit:summarize"

        handler = ToolRegistry.build_handler()
        assert handler is not None
        result = handler(
            "summarize",
            {"value": 7},
            type("Ctx", (), {"caller_tenant": "tenant-a"})(),
        )
        assert result == {"value": 7, "tenant": "tenant-a"}
    finally:
        ToolRegistry.clear()
        FederatedToolkit._registry.pop("ContractToolkit", None)
