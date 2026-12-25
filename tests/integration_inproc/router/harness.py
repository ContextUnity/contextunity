"""Declarative in-process Router gRPC test harness and registration bundle builder."""

from __future__ import annotations

import copy
import os
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from types import TracebackType
from typing import TYPE_CHECKING, Literal, Self
from uuid import UUID

import grpc
import pytest
from contextunity.core import (
    BrainClient,
    ContextToken,
    ContextUnit,
    RouterClient,
    TokenBuilder,
    contextunit_pb2,
    create_grpc_metadata_with_token,
    get_signing_backend,
    router_pb2_grpc,
)
from contextunity.core.config import get_core_config
from contextunity.core.engram_operations import EngramOperationReceipt, decode_engram_operation_receipt
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.manifest.bundle_hash import compute_registration_bundle_hash
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.agentic_guidance import InvocationOrigin
from contextunity.core.sdk.payload import get_str
from contextunity.core.sdk.responses import TraceFinalizationReceipt, TraceRecord
from contextunity.core.sdk.types import GrpcMetadata
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.signing.protocols import AuthBackend
from contextunity.core.tokens import ProjectBound
from contextunity.core.types import ContextUnitPayload, JsonDict, JsonValue, is_json_dict
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.config import get_core_config as get_router_config
from contextunity.router.core.context import get_current_access_token
from contextunity.router.cortex.compiler.node_executors import llm as llm_module
from contextunity.router.cortex.consolidation.service import EngramConsolidationService
from contextunity.router.cortex.types import GraphNodeExecutor
from contextunity.router.modules.models.agentic_guidance import (
    AgenticGuidancePolicy,
    default_agentic_guidance_release,
)
from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import (
    FinalTextEvent,
    ModelRequest,
    ModelResponse,
    ModelStreamEvent,
)
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import (
    DispatcherExecutionPorts,
    TerminalTraceWriter,
    default_dispatcher_execution_ports,
)
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.router.service.mixins.execution.trace_persistence import finalize_terminal_trace
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    ProjectGraphMap,
    ResolvedGraph,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.registration_redis import (
    RegistrationRedisStore,
    open_registration_redis_store,
)
from fakeredis import FakeAsyncRedis
from langchain_core.runnables import RunnableConfig

if TYPE_CHECKING:
    from contextunity.core.router_pb2_grpc import RouterServiceAsyncStub

RouterRole = Literal["executor", "admin", "read_only", "registrar", "denied"]
RouterRedisMode = Literal["disabled", "memory", "live"]
EngramRpcMethod = Literal[
    "RunEngramConsolidation",
    "GetEngramConsolidationStatus",
    "ExplainEngramConsolidation",
]

DEFAULT_PROJECT_ID = "test-project"
DEFAULT_TENANT_ID = "tenant-1"
DEFAULT_GRAPH_KEY = "test_graph"
DEFAULT_LIVE_REDIS_URL = os.environ.get("CU_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")
_DEFAULT_MEMORY_REDIS_URL = "redis://inproc-router-harness/0"
_DEFAULT_PLATFORM_SECRET = "test-secret-1234"
_DEFAULT_MODEL_RUN_ID = UUID("10000000-0000-4000-8000-000000000010")
_DEFAULT_GUIDANCE_EVIDENCE = AgenticGuidancePolicy(default_agentic_guidance_release()).resolve(
    InvocationOrigin.GRAPH_LLM_NODE
)

_EXECUTOR_PERMISSIONS: tuple[str, ...] = (
    Permissions.PRIVACY_ANONYMIZE,
    Permissions.PRIVACY_CHECK_PII,
    Permissions.PRIVACY_DEANONYMIZE,
    Permissions.ROUTER_EXECUTE,
    Permissions.ROUTER_EXECUTE_NODE,
    Permissions.TRACE_READ,
    Permissions.TRACE_WRITE,
)
_READ_ONLY_PERMISSIONS: tuple[str, ...] = (
    Permissions.ROUTER_INTROSPECT,
    Permissions.TRACE_READ,
    "router:engram:read",
)
_ADMIN_BASE_PERMISSIONS: tuple[str, ...] = (
    Permissions.ADMIN_READ,
    Permissions.ADMIN_WRITE,
    *_EXECUTOR_PERMISSIONS,
    Permissions.ROUTER_EXECUTE_TOOL,
    Permissions.ROUTER_INTROSPECT,
    "router:engram:consolidate",
    "router:engram:read",
)


def _role_permissions(role: RouterRole, project_id: str) -> tuple[str, ...]:
    if role == "executor":
        return _EXECUTOR_PERMISSIONS
    if role == "admin":
        return (*_ADMIN_BASE_PERMISSIONS, f"tools:register:{project_id}")
    if role == "read_only":
        return _READ_ONLY_PERMISSIONS
    if role == "registrar":
        return (Permissions.ROUTER_INTROSPECT, f"tools:register:{project_id}")
    return ()


def _extract_bundle_tenants(bundle: JsonDict, fallback: tuple[str, ...]) -> tuple[str, ...]:
    raw_tenants = bundle.get("allowed_tenants")
    if not isinstance(raw_tenants, list):
        return fallback
    tenants = tuple(item for item in raw_tenants if isinstance(item, str))
    return tenants or fallback


def _default_graphs(default_graph: JsonValue) -> JsonDict:
    graph_key = default_graph if isinstance(default_graph, str) else DEFAULT_GRAPH_KEY
    return {graph_key: {"builtin": "dispatcher", "router_callbacks": ["allowed_node"]}}


@dataclass(frozen=True)
class ManifestBundleBuilder:
    """Immutable fluent builder for valid Router registration bundles."""

    project_id: str = DEFAULT_PROJECT_ID
    allowed_tenants: tuple[str, ...] = (DEFAULT_TENANT_ID,)
    default_graph: JsonValue = DEFAULT_GRAPH_KEY
    include_default_graph: bool = True
    graphs: JsonDict | None = None
    policy: JsonDict = field(default_factory=dict)
    services: JsonDict | None = None
    extra_fields: JsonDict = field(default_factory=dict)

    def _graphs_copy(self) -> JsonDict:
        base = _default_graphs(self.default_graph) if self.graphs is None else self.graphs
        return copy.deepcopy(base)

    def with_project(self, project_id: str) -> Self:
        return replace(self, project_id=project_id)

    def with_tenants(self, *tenants: str) -> Self:
        return replace(self, allowed_tenants=tenants)

    def with_default_graph(self, default_graph: JsonValue) -> Self:
        return replace(self, default_graph=copy.deepcopy(default_graph), include_default_graph=True)

    def without_default_graph(self) -> Self:
        return replace(self, include_default_graph=False)

    def with_graph(
        self,
        key: str,
        spec: JsonValue,
        *,
        set_default: bool = False,
        replace_graphs: bool = False,
    ) -> Self:
        graphs: JsonDict = {} if replace_graphs else self._graphs_copy()
        graphs[key] = copy.deepcopy(spec)
        if set_default:
            return replace(self, graphs=graphs, default_graph=key, include_default_graph=True)
        return replace(self, graphs=graphs)

    def with_graphs(self, graphs: JsonDict, *, default_graph: JsonValue | None = None) -> Self:
        copied = copy.deepcopy(graphs)
        if default_graph is not None:
            return replace(self, graphs=copied, default_graph=copy.deepcopy(default_graph), include_default_graph=True)
        return replace(self, graphs=copied)

    def with_callbacks(self, graph_key: str, *callbacks: str) -> Self:
        graphs = self._graphs_copy()
        existing = graphs.get(graph_key)
        entry: JsonDict = copy.deepcopy(existing) if is_json_dict(existing) else {"builtin": "dispatcher"}
        entry["router_callbacks"] = list(callbacks)
        graphs[graph_key] = entry
        return replace(self, graphs=graphs)

    def with_federated_tools(
        self,
        graph_key: str,
        tools: Sequence[JsonDict],
        *,
        allowed_tools: Sequence[str] | None = None,
    ) -> Self:
        graphs = self._graphs_copy()
        existing = graphs.get(graph_key)
        entry: JsonDict = copy.deepcopy(existing) if is_json_dict(existing) else {"builtin": "dispatcher"}
        existing_config = entry.get("config")
        config: JsonDict = copy.deepcopy(existing_config) if is_json_dict(existing_config) else {}
        config["federated_tools"] = [copy.deepcopy(tool) for tool in tools]
        entry["config"] = config
        graphs[graph_key] = entry
        policy = copy.deepcopy(self.policy)
        if allowed_tools is not None:
            policy["allowed_tools"] = list(allowed_tools)
        return replace(self, graphs=graphs, policy=policy)

    def with_services(self, services: JsonDict) -> Self:
        return replace(self, services=copy.deepcopy(services))

    def with_extra_field(self, key: str, value: JsonValue) -> Self:
        extra_fields = copy.deepcopy(self.extra_fields)
        extra_fields[key] = copy.deepcopy(value)
        return replace(self, extra_fields=extra_fields)

    def build(self) -> JsonDict:
        bundle: JsonDict = {
            "project_id": self.project_id,
            "allowed_tenants": list(self.allowed_tenants),
            "graph": self._graphs_copy(),
            "policy": copy.deepcopy(self.policy),
        }
        if self.include_default_graph:
            bundle["default_graph"] = copy.deepcopy(self.default_graph)
        if self.services is not None:
            bundle["services"] = copy.deepcopy(self.services)
        for key, value in self.extra_fields.items():
            bundle[key] = copy.deepcopy(value)
        return bundle

    def content_hash(self) -> str:
        payload: dict[str, object] = dict(self.build())
        return compute_registration_bundle_hash(payload)

    def to_context_unit(self, *, provenance: Sequence[str] | None = None) -> ContextUnit:
        return ContextUnit(
            payload={"bundle": self.build()},
            provenance=list(provenance) if provenance is not None else ["inproc:register_manifest"],
        )


class _PromptEvidenceNode:
    """Direct-node seam emitting canonical system-prompt callback evidence."""

    def __init__(self, *, prompt_ref: str, prompt_version: str, output: JsonDict) -> None:
        self._prompt_ref = prompt_ref
        self._prompt_version = prompt_version
        self._output = copy.deepcopy(output)

    async def ainvoke(self, input: object, *, config: RunnableConfig | None = None) -> object:
        _ = input
        callbacks = config.get("callbacks") if config is not None else None
        if isinstance(callbacks, list):
            for callback in callbacks:
                if isinstance(callback, RuntimeRunRecorder):
                    await callback.on_chat_model_start(
                        {"name": "prompt-evidence-model"},
                        [],
                        run_id=_DEFAULT_MODEL_RUN_ID,
                        invocation_params={
                            "prompt_ref": self._prompt_ref,
                            "prompt_version": self._prompt_version,
                        },
                        guidance_evidence=_DEFAULT_GUIDANCE_EVIDENCE,
                    )
                    await callback.on_llm_end(object(), run_id=_DEFAULT_MODEL_RUN_ID)
        return copy.deepcopy(self._output)


class PromptEvidenceGraph:
    """Typed RunnableGraph seam double for Router direct-node callback proofs."""

    def __init__(
        self,
        *,
        node_name: str = "prompt_evidence",
        prompt_ref: str = "src/prompts.py::SYSTEM",
        prompt_version: str = "deadbeef",
        output: JsonDict | None = None,
    ) -> None:
        self.node_name = node_name
        node_output: JsonDict = {"answer": "node-ok"} if output is None else output
        self._nodes: dict[str, GraphNodeExecutor] = {
            node_name: _PromptEvidenceNode(
                prompt_ref=prompt_ref,
                prompt_version=prompt_version,
                output=node_output,
            )
        }
        self.resolutions: list[tuple[str, str, frozenset[str]]] = []

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    def resolve(
        self,
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        self.resolutions.append((graph_name, tenant_id, frozenset(project_graphs)))
        return ResolvedGraph(graph_name, self)

    def execution_ports(
        self,
        *,
        terminal_writer: TerminalTraceWriter | None = None,
    ) -> DispatcherExecutionPorts:
        defaults = default_dispatcher_execution_ports()
        return DispatcherExecutionPorts(
            access=defaults.access,
            resolve_graph=self.resolve,
            terminal_writer=terminal_writer or defaults.terminal_writer,
        )

    async def ainvoke(self, input: object, *, config: RunnableConfig | None = None, **kwargs: object) -> object:
        _ = input, config, kwargs
        return {"answer": "graph-ok"}

    async def astream_events(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        version: str = "v2",
        **kwargs: object,
    ) -> AsyncGenerator[dict[str, object], None]:
        _ = input, config, version, kwargs
        if False:
            yield {}


class RetryAfterCommitTerminalWriter:
    """Inject post-commit transport failures through the real Brain trace writer."""

    def __init__(self, *, fail_calls: int = 1) -> None:
        self.calls = 0
        self._fail_calls = fail_calls

    async def write(
        self,
        *,
        tenant_id: str,
        params: ExecuteAgentPayload,
        metadata: ExecutionMetadata,
        effective_user_id: str | None,
        graph_name: str,
        terminal_snapshot: TerminalTraceSnapshot,
    ) -> TraceFinalizationReceipt:
        receipt = await finalize_terminal_trace(
            tenant_id=tenant_id,
            params=params,
            metadata=metadata,
            effective_user_id=effective_user_id,
            graph_name=graph_name,
            terminal_snapshot=terminal_snapshot,
        )
        self.calls += 1
        if self.calls <= self._fail_calls:
            raise ConnectionError("post-commit terminal transport failure")
        return receipt


class _StaticLLMProvider(BaseLLM):
    """Protocol-sized LLM fake behind the real Router/Shield transport seam."""

    def __init__(self, *, response_text: str) -> None:
        super().__init__(provider="test", model_name="manifest-model")
        self._response_text = response_text

    async def _generate(self, request: ModelRequest) -> ModelResponse:
        del request
        return ModelResponse(text=self._response_text, raw_provider=self.provider_info)

    async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
        del request
        yield FinalTextEvent(text=self._response_text)


class StaticModelRegistry:
    """Typed LLM-node model registry double recording model keys and attenuated scopes."""

    def __init__(self, *, response_text: str = "graph-manifest-model-output") -> None:
        self._response_text = response_text
        self.observed_model_keys: list[str] = []
        self.observed_permissions: list[tuple[str, ...]] = []

    def create_llm(self, key: str, *, config: RouterConfig | None = None, **kwargs: object) -> BaseLLM:
        del config, kwargs
        self.observed_model_keys.append(key)
        token = get_current_access_token()
        self.observed_permissions.append(token.permissions if token is not None else ())
        return _StaticLLMProvider(response_text=self._response_text)

    def install(self, monkeypatch: pytest.MonkeyPatch) -> Self:
        runtime_ports = llm_module.LLMNodeRuntimePorts(
            registry=self,
            events=llm_module.default_llm_node_runtime_ports().events,
        )
        monkeypatch.setattr(llm_module, "default_llm_node_runtime_ports", lambda: runtime_ports)
        return self


@asynccontextmanager
async def live_registration_store(
    *project_ids: str,
    config: RouterConfig | None = None,
    redis_url: str = DEFAULT_LIVE_REDIS_URL,
) -> AsyncGenerator[RegistrationRedisStore]:
    """Open and deterministically clean a live Redis registration store for live tests."""
    router_config = config or get_router_config()
    mp = pytest.MonkeyPatch()
    mp.setattr(router_config.redis, "enabled", True)
    mp.setattr(router_config.redis, "url", redis_url)
    store: RegistrationRedisStore | None = None
    try:
        store = await open_registration_redis_store()
        if store is None:
            raise RuntimeError("Live Redis registration store unavailable")
        for project_id in project_ids:
            await store.remove(project_id)
        yield store
    finally:
        if store is not None:
            try:
                for project_id in project_ids:
                    await store.remove(project_id)
            finally:
                await store.close()
        mp.undo()


class RouterHarness:
    """In-process Router gRPC harness encapsulating server, Redis, auth, and RPC helpers."""

    def __init__(
        self,
        *,
        config: RouterConfig | None = None,
        project_id: str = DEFAULT_PROJECT_ID,
        tenants: tuple[str, ...] = (DEFAULT_TENANT_ID,),
        redis_mode: RouterRedisMode = "memory",
        redis_url: str | None = None,
        redis_backend: FakeAsyncRedis | None = None,
        redis_error: Exception | None = None,
        execution_ports: DispatcherExecutionPorts | None = None,
        engram_consolidation: EngramConsolidationService | None = None,
        dispatcher: DispatcherService | None = None,
        model_registry: StaticModelRegistry | None = None,
        runtime_evidence_v1: bool | None = None,
        brain_url: str | None = None,
        platform_secret: str | None = None,
    ) -> None:
        self._explicit_config = config
        self._project_id = project_id
        self._tenants = tenants
        self._redis_mode = redis_mode
        self._redis_url = redis_url
        self._explicit_redis = redis_backend
        self._redis_error = redis_error
        self._execution_ports = execution_ports
        self._engram_consolidation = engram_consolidation
        self._explicit_dispatcher = dispatcher
        self._model_registry = model_registry
        self._runtime_evidence_v1 = runtime_evidence_v1
        self._brain_url = brain_url
        self._platform_secret = platform_secret

        self._mp = pytest.MonkeyPatch()
        self._config: RouterConfig | None = None
        self._dispatcher: DispatcherService | None = None
        self._server: grpc.aio.Server | None = None
        self._address: str | None = None
        self._redis: FakeAsyncRedis | None = None
        self._owns_redis = False
        self._previous_signing_backend: AuthBackend | None = None
        self._replaced_signing_backend = False

    @property
    def address(self) -> str:
        if self._address is None:
            raise RuntimeError("RouterHarness is not started; enter it with 'async with'")
        return self._address

    @property
    def config(self) -> RouterConfig:
        if self._config is None:
            raise RuntimeError("RouterHarness is not started; enter it with 'async with'")
        return self._config

    @property
    def dispatcher(self) -> DispatcherService:
        if self._dispatcher is None:
            raise RuntimeError("RouterHarness is not started; enter it with 'async with'")
        return self._dispatcher

    @property
    def redis(self) -> FakeAsyncRedis | None:
        return self._redis

    @classmethod
    def mint_token(
        cls,
        role: RouterRole = "executor",
        *,
        project_id: str = DEFAULT_PROJECT_ID,
        tenants: tuple[str, ...] = (DEFAULT_TENANT_ID,),
        user_id: str = "user-123",
        extra_permissions: tuple[str, ...] = (),
        ttl_s: float = 3600.0,
    ) -> ContextToken:
        """Mint a typed Router capability token without booting a gRPC server."""
        permissions = tuple(dict.fromkeys((*_role_permissions(role, project_id), *extra_permissions)))
        return TokenBuilder().mint_root(
            user_ctx={},
            permissions=permissions,
            project_binding=ProjectBound(project_id),
            allowed_tenants=tenants,
            user_id=user_id,
            ttl_s=ttl_s,
        )

    def token(
        self,
        role: RouterRole = "executor",
        *,
        project_id: str | None = None,
        tenants: tuple[str, ...] | None = None,
        user_id: str = "user-123",
        extra_permissions: tuple[str, ...] = (),
        ttl_s: float = 3600.0,
    ) -> ContextToken:
        """Mint a capability token scoped to this harness's project and tenants."""
        return self.mint_token(
            role,
            project_id=project_id or self._project_id,
            tenants=self._tenants if tenants is None else tenants,
            user_id=user_id,
            extra_permissions=extra_permissions,
            ttl_s=ttl_s,
        )

    @asynccontextmanager
    async def client(
        self,
        role: RouterRole = "executor",
        *,
        token: ContextToken | None = None,
        project_id: str | None = None,
        tenants: tuple[str, ...] | None = None,
        extra_permissions: tuple[str, ...] = (),
    ) -> AsyncGenerator[RouterClient]:
        """Yield a connected RouterClient authenticated for the requested role."""
        effective_token = token or self.token(
            role,
            project_id=project_id,
            tenants=tenants,
            extra_permissions=extra_permissions,
        )
        router_client = RouterClient(host=self.address, token=effective_token)
        try:
            yield router_client
        finally:
            await router_client.close()

    @asynccontextmanager
    async def stub(self) -> AsyncGenerator[RouterServiceAsyncStub]:
        """Yield the generated raw stub for calls the typed helpers do not cover."""
        channel = grpc.aio.insecure_channel(self.address)
        try:
            yield router_pb2_grpc.RouterServiceStub(channel)
        finally:
            await channel.close()

    async def register_manifest(
        self,
        bundle: JsonDict | ManifestBundleBuilder,
        *,
        token: ContextToken | None = None,
        include_token: bool = True,
        token_project_id: str | None = None,
        raw_bearer: str | None = None,
    ) -> ContextUnitPayload:
        """Call RegisterManifest and return raw payload or propagate AioRpcError."""
        bundle_dict = bundle.build() if isinstance(bundle, ManifestBundleBuilder) else bundle
        request_pb = ContextUnit(
            payload={"bundle": bundle_dict},
            provenance=["inproc:register_manifest"],
        ).to_protobuf(contextunit_pb2)
        if raw_bearer is not None:
            metadata: GrpcMetadata = (("authorization", f"Bearer {raw_bearer}"),)
        elif not include_token:
            metadata = ()
        else:
            if token is None:
                bundle_project = get_str(bundle_dict, "project_id") or self._project_id
                bundle_tenants = _extract_bundle_tenants(bundle_dict, self._tenants)
                effective_token = self.token(
                    "registrar",
                    project_id=token_project_id or bundle_project,
                    tenants=bundle_tenants,
                )
            else:
                effective_token = token
            metadata = create_grpc_metadata_with_token(effective_token, backend=get_signing_backend())
        async with self.stub() as stub:
            response_pb = await stub.RegisterManifest(request_pb, metadata=metadata)
        return ContextUnit.from_protobuf(response_pb).payload

    async def read_traces(
        self,
        *,
        agent_id: str,
        token: ContextToken | None = None,
        user_id: str = "user-123",
        tenant_id: str | None = None,
    ) -> list[TraceRecord]:
        """Read execution traces from the configured Brain server without asserting."""
        if self._brain_url is None:
            raise RuntimeError("RouterHarness.read_traces requires brain_url to be configured")
        effective_token = token or self.token("executor", user_id=user_id)
        effective_tenant = tenant_id or self._tenants[0]
        async with BrainClient(host=self._brain_url, token=effective_token, tenant_id=effective_tenant) as reader:
            return await reader.get_traces(tenant_id=effective_tenant, user_id=user_id, agent_id=agent_id)

    async def introspect_registrations(
        self,
        project_id: str | None = None,
        *,
        token: ContextToken | None = None,
        tenants: tuple[str, ...] | None = None,
    ) -> ContextUnitPayload:
        """Call IntrospectRegistrations and return raw payload or propagate AioRpcError."""
        target_project = project_id or self._project_id
        effective_token = token or self.token("registrar", project_id=target_project, tenants=tenants)
        request_pb = ContextUnit(payload={"project_id": target_project}).to_protobuf(contextunit_pb2)
        metadata = create_grpc_metadata_with_token(effective_token, backend=get_signing_backend())
        async with self.stub() as stub:
            response_pb = await stub.IntrospectRegistrations(request_pb, metadata=metadata)
        return ContextUnit.from_protobuf(response_pb).payload

    async def invoke_engram_rpc(
        self,
        method: EngramRpcMethod,
        payload: ContextUnitPayload,
        *,
        token: ContextToken | None = None,
    ) -> EngramOperationReceipt:
        """Invoke a Router Engram consolidation RPC with explicit token or unauthenticated."""
        metadata: GrpcMetadata = (
            () if token is None else create_grpc_metadata_with_token(token, backend=get_signing_backend())
        )
        request_pb = ContextUnit(payload=payload).to_protobuf(contextunit_pb2)
        async with self.stub() as stub:
            if method == "RunEngramConsolidation":
                response_pb = await stub.RunEngramConsolidation(request_pb, metadata=metadata)
            elif method == "GetEngramConsolidationStatus":
                response_pb = await stub.GetEngramConsolidationStatus(request_pb, metadata=metadata)
            else:
                response_pb = await stub.ExplainEngramConsolidation(request_pb, metadata=metadata)
        return decode_engram_operation_receipt(ContextUnit.from_protobuf(response_pb).payload)

    def _configure_redis(self, router_config: RouterConfig) -> None:
        core_config = get_core_config()
        if self._redis_mode == "memory":
            redis_instance = self._explicit_redis or FakeAsyncRedis(decode_responses=True)
            self._redis = redis_instance
            self._owns_redis = self._explicit_redis is None
            redis_url = self._redis_url or _DEFAULT_MEMORY_REDIS_URL
            redis_error = self._redis_error

            def _fake_from_url(*_args: object, **_kwargs: object) -> FakeAsyncRedis:
                if redis_error is not None:
                    raise redis_error
                return redis_instance

            self._mp.setattr("redis.asyncio.from_url", _fake_from_url)
            self._mp.setattr(router_config.redis, "enabled", True)
            self._mp.setattr(router_config.redis, "url", redis_url)
            self._mp.setattr(core_config.redis, "enabled", True)
            self._mp.setattr(core_config.redis, "url", redis_url)
        elif self._redis_mode == "live":
            self._redis = None
            live_url = self._redis_url or DEFAULT_LIVE_REDIS_URL
            self._mp.setattr(router_config.redis, "enabled", True)
            self._mp.setattr(router_config.redis, "url", live_url)
        else:
            self._redis = None
            self._mp.setattr(router_config.redis, "enabled", False)
            self._mp.setattr(core_config.redis, "enabled", False)

    async def _cleanup(self) -> None:
        try:
            if self._server is not None:
                await self._server.stop(5.0)
                self._server = None
                self._address = None
        finally:
            try:
                if self._redis is not None and self._owns_redis:
                    await self._redis.aclose()
                    self._redis = None
                    self._owns_redis = False
            finally:
                self._restore_process_state()

    def _restore_process_state(self) -> None:
        self._mp.undo()
        if self._replaced_signing_backend:
            if self._previous_signing_backend is None:
                reset_signing_backend()
            else:
                set_signing_backend(self._previous_signing_backend)
            self._replaced_signing_backend = False

    async def __aenter__(self) -> Self:
        try:
            router_config = self._explicit_config or get_router_config()
            self._config = router_config
            core_config = get_core_config()
            if self._platform_secret is not None:
                self._mp.setenv("CU_PLATFORM_SECRET", self._platform_secret)
                self._mp.setattr(router_config.security, "platform_secret", self._platform_secret)
                self._mp.setattr(core_config.security, "platform_secret", self._platform_secret)
            secret = router_config.security.platform_secret or _DEFAULT_PLATFORM_SECRET
            try:
                self._previous_signing_backend = get_signing_backend()
            except ConfigurationError:
                self._previous_signing_backend = None
            if (
                self._project_id != DEFAULT_PROJECT_ID
                or self._platform_secret is not None
                or self._previous_signing_backend is None
            ):
                set_signing_backend(HmacBackend(self._project_id, secret))
                self._replaced_signing_backend = True

            if self._runtime_evidence_v1 is not None:
                self._mp.setattr(router_config, "runtime_evidence_v1", self._runtime_evidence_v1)
            if self._brain_url is not None:
                self._mp.setattr(core_config, "brain_url", self._brain_url)

            self._configure_redis(router_config)
            if self._model_registry is not None:
                self._model_registry.install(self._mp)

            self._dispatcher = self._explicit_dispatcher or DispatcherService(
                execution_ports=self._execution_ports,
                engram_consolidation=self._engram_consolidation,
            )
            server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=router_config)])
            router_pb2_grpc.add_RouterServiceServicer_to_server(self._dispatcher, server)
            port = server.add_insecure_port("127.0.0.1:0")
            await server.start()
            self._server = server
            self._address = f"127.0.0.1:{port}"
            return self
        except BaseException:
            await self._cleanup()
            raise

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        _ = exc_type, exc, tb
        await self._cleanup()


__all__ = [
    "DEFAULT_GRAPH_KEY",
    "DEFAULT_LIVE_REDIS_URL",
    "DEFAULT_PROJECT_ID",
    "DEFAULT_TENANT_ID",
    "EngramRpcMethod",
    "ManifestBundleBuilder",
    "PromptEvidenceGraph",
    "RetryAfterCommitTerminalWriter",
    "RouterHarness",
    "RouterRedisMode",
    "RouterRole",
    "StaticModelRegistry",
    "live_registration_store",
]
