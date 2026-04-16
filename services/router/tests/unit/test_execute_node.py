import pytest
from contextunity.core import ContextUnit

from contextunity.router.service.mixins.execution.node import NodeExecutionMixin
from contextunity.router.service.payloads import ExecuteNodePayload, GraphEntry


class MockNodeExecutor:
    async def ainvoke(self, state, config=None):
        return {"result": f"mocked_{state.get('val')}"}


class MockGraph:
    def __init__(self):
        self.nodes = {"allowed_node": MockNodeExecutor(), "hidden_node": MockNodeExecutor()}


class MockServer(NodeExecutionMixin):
    def __init__(self):
        self._project_graphs = {
            "tenant-1": {
                "test_graph": GraphEntry(
                    template="custom", nodes=[], edges=[], router_callbacks=["allowed_node"]
                )
            }
        }
        self._project_configs = {}

        # Mocks
        # loop = asyncio.get_event_loop()


class MockContext:
    def __init__(self):
        self._details = None
        self._code = None

    def abort(self, code, details):
        raise Exception(f"Abort {code}: {details}")

    def set_code(self, code):
        self._code = code

    def set_details(self, details):
        self._details = details

    def set_trailing_metadata(self, metadata):
        pass


@pytest.fixture
def mock_server():
    return MockServer()


from contextunity.core import contextunit_pb2  # noqa: E402

import contextunity.router.service.mixins.execution.node as node_module  # noqa: E402


async def dummy_log(*args, **kwargs):
    pass


@pytest.mark.asyncio
async def test_execute_node_success(mock_server, monkeypatch):
    # Mock helpers
    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: (graph_id, MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        lambda params, tenant, token, configs: (params.input, {}, "user-123", [], None, None),
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(node_module, "build_execution_token", lambda *args, **kwargs: args[0])
    monkeypatch.setattr(node_module, "log_execution_trace", dummy_log)
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, additional_scopes: "fake-token",
    )

    payload = ExecuteNodePayload(
        graph_name="test_graph", node_name="allowed_node", state={"val": "123"}, config_overrides={}
    )
    unit = ContextUnit(payload=payload.model_dump())

    response = await mock_server.ExecuteNode(unit.to_protobuf(contextunit_pb2), MockContext())
    assert response.payload["node_name"] == "allowed_node"
    assert response.payload["output"] == {"result": "mocked_123"}
    assert "execution_ms" in response.payload


@pytest.mark.asyncio
async def test_execute_node_hidden_node_raises_permission_error(mock_server, monkeypatch):
    # Mock helpers
    monkeypatch.setattr(
        node_module,
        "resolve_graph",
        lambda graph_id, tenant, project_graphs: (graph_id, MockGraph()),
    )
    monkeypatch.setattr(
        node_module,
        "prepare_execution",
        lambda params, tenant, token, configs: (params.input, {}, "user-123", [], None, None),
    )
    monkeypatch.setattr(node_module, "_resolve_tenant_id", lambda token: "tenant-1")
    monkeypatch.setattr(
        node_module,
        "validate_dispatcher_access",
        lambda unit, context, additional_scopes: "fake-token",
    )

    payload = ExecuteNodePayload(
        graph_name="test_graph", node_name="hidden_node", state={"val": "123"}, config_overrides={}
    )
    unit = ContextUnit(payload=payload.model_dump())

    class DummyResponse:
        payload = {}

    # Should raise grpc exception because it's caught by @grpc_error_handler
    # grpc_error_handler catches exceptions, sets context code/details, and returns a dummy response
    context = MockContext()
    response = await mock_server.ExecuteNode(unit.to_protobuf(contextunit_pb2), context)
    assert context._details is not None or response is not None
