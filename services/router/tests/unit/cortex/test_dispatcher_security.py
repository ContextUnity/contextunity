"""Public DispatcherService security contracts for direct node execution."""

from __future__ import annotations

from collections.abc import Generator
from typing import TYPE_CHECKING

import pytest
from contextunity.core import (
    ContextToken,
    ContextUnit,
    ProjectBound,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
)
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from grpc.aio import Metadata
from unit.runtime_evidence_server_support import (
    GRAPH_KEY,
    NODE_NAME,
    PROJECT_ID,
    TENANT_ID,
    RuntimeEvidenceContext,
    RuntimeEvidenceGraph,
    RuntimeEvidenceTerminalCapture,
    create_runtime_evidence_server,
    runtime_evidence_registration_bundle,
)

from contextunity.router.service.execution_ports import DispatcherExecutionPorts
from contextunity.router.service.mixins.execution.types import ProjectGraphMap, ResolvedGraph
from contextunity.router.service.payloads import ExecuteNodePayload

if TYPE_CHECKING:
    from contextunity.core.sdk.models import SecurityScopes


@pytest.fixture(autouse=True)
def _configured_signing_backend() -> Generator[None, None, None]:
    set_signing_backend(HmacBackend(PROJECT_ID, "bootstrap-secret"))
    try:
        yield
    finally:
        reset_signing_backend()


_ = _configured_signing_backend


def _ports(
    *,
    graph_id: str,
    graph: RuntimeEvidenceGraph,
    terminal_capture: RuntimeEvidenceTerminalCapture,
    production_resolver: bool = False,
    resolution_calls: list[str] | None = None,
) -> DispatcherExecutionPorts:
    from contextunity.router.service.execution_ports import default_dispatcher_execution_ports

    def resolve(graph_name: str, tenant_id: str, project_graphs: ProjectGraphMap) -> ResolvedGraph:
        _ = graph_name, tenant_id, project_graphs
        if resolution_calls is not None:
            resolution_calls.append(graph_name)
        return ResolvedGraph(graph_id, graph)

    defaults = default_dispatcher_execution_ports()
    return DispatcherExecutionPorts(
        access=defaults.access,
        resolve_graph=defaults.resolve_graph if production_resolver else resolve,
        terminal_writer=terminal_capture.write,
    )


async def _server(
    *,
    project_id: str = PROJECT_ID,
    tenant_id: str = TENANT_ID,
    callbacks: tuple[str, ...] = (NODE_NAME,),
    production_resolver: bool = False,
    resolution_calls: list[str] | None = None,
    resolved_graph_id: str | None = None,
):
    graph_id = resolved_graph_id or f"project:{project_id}:{GRAPH_KEY}"
    set_signing_backend(HmacBackend(project_id, "bootstrap-secret"))
    terminal_capture = RuntimeEvidenceTerminalCapture()
    graph = RuntimeEvidenceGraph((NODE_NAME,))
    registration_token = ContextToken(
        token_id=f"registration:{project_id}",
        user_id="user-123",
        permissions=(f"tools:register:{project_id}",),
        project_binding=ProjectBound(project_id),
        allowed_tenants=(tenant_id,),
    )
    metadata = Metadata(
        *create_grpc_metadata_with_token(registration_token, backend=get_signing_backend())
    )
    server = await create_runtime_evidence_server(
        RuntimeEvidenceContext(metadata),
        execution_ports=_ports(
            graph_id=graph_id,
            graph=graph,
            terminal_capture=terminal_capture,
            production_resolver=production_resolver,
            resolution_calls=resolution_calls,
        ),
        registration_bundle=runtime_evidence_registration_bundle(
            project_id=project_id,
            tenant_id=tenant_id,
            callbacks=callbacks,
        ),
    )
    return server, graph, terminal_capture


def _request(
    node_name: str = NODE_NAME,
    *,
    project_id: str = PROJECT_ID,
    graph_name: str | None = None,
    security: "SecurityScopes | None" = None,
) -> contextunit_pb2.ContextUnit:
    from contextunity.core.sdk.models import SecurityScopes

    return ContextUnit(
        payload=ExecuteNodePayload(
            graph_name=graph_name or f"project:{project_id}:{GRAPH_KEY}",
            node_name=node_name,
            state={"request": "node"},
        ).model_dump(),
        security=SecurityScopes() if security is None else security,
    ).to_protobuf(contextunit_pb2)


async def _execute_with_token(
    server: object,
    request: contextunit_pb2.ContextUnit,
    token: ContextToken,
) -> tuple[contextunit_pb2.ContextUnit, RuntimeEvidenceContext]:
    from contextunity.core.authz.context import (
        VerifiedAuthContext,
        reset_auth_context,
        set_auth_context,
    )

    from contextunity.router.service.dispatcher_service import DispatcherService

    context = RuntimeEvidenceContext()
    assert isinstance(server, DispatcherService)
    set_auth_context(VerifiedAuthContext.from_token(token, "test-token"))
    try:
        response = await server.ExecuteNode(request, context)
    finally:
        reset_auth_context()
    return response, context


@pytest.mark.asyncio
async def test_execute_node_accepts_registered_project_and_tenant():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(
        resolution_calls=resolution_calls, project_id="project-acme", tenant_id="tenant-acme"
    )

    response, context = await _execute_with_token(
        server,
        _request(project_id="project-acme"),
        ContextToken(
            token_id="accepted",
            user_id="user-123",
            project_binding=ProjectBound("project-acme"),
            permissions=("router:execute_node",),
            allowed_tenants=("tenant-acme",),
        ),
    )

    assert context.code_value is None
    assert response.payload["node_name"] == NODE_NAME
    assert response.payload["output"] == {"answer": "node-ok"}
    assert len(terminal_capture.snapshots) == 1
    assert graph.invocation_count == 1
    assert terminal_capture.snapshots[0].identity.graph_id == "project:project-acme:graph-1"
    assert resolution_calls == ["project:project-acme:graph-1"]


@pytest.mark.asyncio
async def test_execute_node_denies_unregistered_callback_without_terminal_mutation():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(callbacks=(), resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(),
        ContextToken(
            token_id="callback",
            project_binding=ProjectBound(PROJECT_ID),
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert "output" not in response.payload
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_missing_permission_without_terminal_mutation():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server, _request(), ContextToken(token_id="denied", allowed_tenants=(TENANT_ID,))
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_missing_auth_context_without_terminal_mutation():
    from contextunity.core.authz.context import reset_auth_context

    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)
    reset_auth_context()
    context = RuntimeEvidenceContext()

    response = await server.ExecuteNode(_request(), context)

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_expired_token_without_terminal_mutation():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(),
        ContextToken(
            token_id="expired",
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
            exp_unix=0.0,
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_unit_scope_without_terminal_mutation():
    from contextunity.core.sdk.models import SecurityScopes

    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(security=SecurityScopes(read=["unit:read"])),
        ContextToken(
            token_id="scope-denied",
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_tenant_mismatched_graph_without_mutation():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(),
        ContextToken(
            token_id="tenant-mismatch",
            project_binding=ProjectBound(PROJECT_ID),
            permissions=("router:execute_node",),
            allowed_tenants=("tenant-other",),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_missing_project_binding_before_graph_lookup():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(),
        ContextToken(
            token_id="missing-project-binding",
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_unqualified_graph_selector_before_graph_lookup():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(graph_name=GRAPH_KEY),
        ContextToken(
            token_id="unqualified-graph",
            project_binding=ProjectBound(PROJECT_ID),
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_unregistered_graph_key_before_graph_lookup():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(resolution_calls=resolution_calls)

    response, context = await _execute_with_token(
        server,
        _request(graph_name=f"project:{PROJECT_ID}:unregistered"),
        ContextToken(
            token_id="unregistered-graph-key",
            project_binding=ProjectBound(PROJECT_ID),
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == []


@pytest.mark.asyncio
async def test_execute_node_denies_resolved_graph_outside_authorized_scope():
    resolution_calls: list[str] = []
    server, graph, terminal_capture = await _server(
        resolution_calls=resolution_calls,
        resolved_graph_id=f"project:other-project:{GRAPH_KEY}",
    )

    response, context = await _execute_with_token(
        server,
        _request(),
        ContextToken(
            token_id="wrong-resolved-project",
            project_binding=ProjectBound(PROJECT_ID),
            permissions=("router:execute_node",),
            allowed_tenants=(TENANT_ID,),
        ),
    )

    assert context.code_value is not None and context.code_value.name == "PERMISSION_DENIED"
    assert context.details_value == "[SECURITY_ERROR] Security request denied"
    assert response.payload["error_type"] == "permission_denied"
    assert terminal_capture.snapshots == []
    assert graph.invocation_count == 0
    assert resolution_calls == [f"project:{PROJECT_ID}:{GRAPH_KEY}"]


pytestmark = pytest.mark.ordinary
