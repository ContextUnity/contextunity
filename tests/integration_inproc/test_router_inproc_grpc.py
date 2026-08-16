"""In-process Router ExecuteNode through the production registration and Brain boundaries."""

from __future__ import annotations

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID, uuid4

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
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.manifest.bundle_hash import compute_registration_bundle_hash
from contextunity.core.sdk.agentic_guidance import InvocationOrigin
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str, get_str_list
from contextunity.core.sdk.responses import TraceFinalizationReceipt
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.signing import HmacBackend, set_signing_backend
from contextunity.core.tokens import ProjectBound
<<<<<<< HEAD
from contextunity.core.types import ContextUnitPayload, JsonDict, is_json_dict
from contextunity.router.core.config import RouterConfig
from contextunity.router.core.registry import graph_registry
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
=======
from contextunity.core.types import JsonDict, is_json_dict
from contextunity.router.core.config import RouterConfig
from contextunity.router.cortex.types import GraphNodeExecutor, RunnableGraph
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
from contextunity.router.modules.observability.run_evidence import TerminalTraceSnapshot
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from contextunity.router.service.dispatcher_service import DispatcherService
from contextunity.router.service.execution_ports import DispatcherExecutionPorts, default_dispatcher_execution_ports
from contextunity.router.service.interceptors import RouterPermissionInterceptor
from contextunity.router.service.mixins.execution.trace_persistence import finalize_terminal_trace
from contextunity.router.service.mixins.execution.types import (
    ExecutionMetadata,
    ProjectGraphMap,
    ResolvedGraph,
)
from contextunity.router.service.payloads import ExecuteAgentPayload
from contextunity.router.service.registration_redis import open_registration_redis_store
from langchain_core.runnables import RunnableConfig
from redis import asyncio as redis_asyncio

_PROJECT_ID = "test-project"
_TENANT_ID = "tenant-1"
_GRAPH_KEY = "test_graph"
_QUALIFIED_GRAPH = f"project:{_PROJECT_ID}:{_GRAPH_KEY}"
_PROMPT_EVIDENCE_NODE = "prompt_evidence"
_MODEL_RUN_ID = UUID("10000000-0000-4000-8000-000000000010")
_GUIDANCE_EVIDENCE = AgenticGuidancePolicy(default_agentic_guidance_release()).resolve(InvocationOrigin.GRAPH_LLM_NODE)


class _PromptEvidenceNode:
    """Direct-node fixture that emits canonical system-prompt callback evidence."""

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
    ) -> object:
        _ = input
        callbacks = config.get("callbacks") if config is not None else None
        if isinstance(callbacks, list):
            for callback in callbacks:
                if isinstance(callback, RuntimeRunRecorder):
                    await callback.on_chat_model_start(
                        {"name": "prompt-evidence-model"},
                        [],
                        run_id=_MODEL_RUN_ID,
                        invocation_params={
                            "prompt_ref": "src/prompts.py::SYSTEM",
                            "prompt_version": "deadbeef",
                        },
                        guidance_evidence=_GUIDANCE_EVIDENCE,
                    )
                    await callback.on_llm_end(object(), run_id=_MODEL_RUN_ID)
        return {"answer": "node-ok"}


class _PromptEvidenceGraph:
    """Direct-node graph fixture with the production RunnableGraph boundary."""

    def __init__(self) -> None:
        self._nodes: dict[str, GraphNodeExecutor] = {_PROMPT_EVIDENCE_NODE: _PromptEvidenceNode()}

    @property
    def nodes(self) -> dict[str, GraphNodeExecutor]:
        return self._nodes

    async def ainvoke(
        self,
        input: object,
        *,
        config: RunnableConfig | None = None,
        **kwargs: object,
    ) -> object:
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


class _RetryAfterCommitTerminalWriter:
    """Inject one after-commit transport failure through the real Brain writer."""

    def __init__(self) -> None:
        self.calls = 0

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
        if self.calls == 1:
            raise ConnectionError("post-commit terminal transport failure")
        return receipt


def _allow_execute_node_token(token_builder: TokenBuilder) -> ContextToken:
    return token_builder.mint_root(
        user_ctx={},
        permissions=(
            "privacy:anonymize",
            "privacy:check_pii",
            "privacy:deanonymize",
            "router:execute_node",
            "trace:read",
            "trace:write",
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="user-123",
        ttl_s=3600.0,
    )


def _registration_bundle() -> JsonDict:
    return {
        "project_id": _PROJECT_ID,
        "allowed_tenants": [_TENANT_ID],
        "default_graph": _GRAPH_KEY,
        "graph": {
            _GRAPH_KEY: {
                "builtin": "dispatcher",
                "router_callbacks": ["allowed_node"],
            }
        },
        "policy": {},
    }


async def _register_manifest(
    addr: str,
    token_builder: TokenBuilder,
    bundle: JsonDict,
) -> ContextUnitPayload:
    project_id = get_str(bundle, "project_id")
    assert project_id
    tenants_raw = bundle.get("allowed_tenants")
    assert isinstance(tenants_raw, list)
    tenant_ids = tuple(tenant for tenant in tenants_raw if isinstance(tenant, str))
    assert len(tenant_ids) == len(tenants_raw)
    channel = grpc.aio.insecure_channel(addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        unit = ContextUnit(payload={"bundle": bundle}, provenance=["inproc:live-redis-registration"])
        response_pb = await stub.RegisterManifest(
            unit.to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(
                token_builder.mint_root(
                    user_ctx={},
                    permissions=("router:introspect", f"tools:register:{project_id}"),
                    project_binding=ProjectBound(project_id),
                    allowed_tenants=tenant_ids,
                    user_id="user-123",
                    ttl_s=3600.0,
                ),
                backend=get_signing_backend(),
            ),
        )
        return ContextUnit.from_protobuf(response_pb).payload
    finally:
        await channel.close()


async def _introspect_registration(
    addr: str,
    token_builder: TokenBuilder,
    project_id: str,
) -> ContextUnitPayload:
    channel = grpc.aio.insecure_channel(addr)
    try:
        stub = router_pb2_grpc.RouterServiceStub(channel)
        unit = ContextUnit(payload={"project_id": project_id})
        response_pb = await stub.IntrospectRegistrations(
            unit.to_protobuf(contextunit_pb2),
            metadata=create_grpc_metadata_with_token(
                token_builder.mint_root(
                    user_ctx={},
                    permissions=("router:introspect", f"tools:register:{project_id}"),
                    project_binding=ProjectBound(project_id),
                    allowed_tenants=(_TENANT_ID,),
                    user_id="user-123",
                    ttl_s=3600.0,
                ),
                backend=get_signing_backend(),
            ),
        )
        return ContextUnit.from_protobuf(response_pb).payload
    finally:
        await channel.close()


@asynccontextmanager
<<<<<<< HEAD
async def _inproc_router_addr(
    router_permission_config: RouterConfig,
    *,
    dispatcher: DispatcherService | None = None,
) -> AsyncGenerator[str]:
    dispatcher = dispatcher or DispatcherService()
=======
async def _inproc_router_addr(router_permission_config: RouterConfig) -> AsyncGenerator[str]:
    dispatcher = DispatcherService()
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
    server = grpc.aio.server(interceptors=[RouterPermissionInterceptor(shield_url="", config=router_permission_config)])
    router_pb2_grpc.add_RouterServiceServicer_to_server(dispatcher, server)
    port = server.add_insecure_port("127.0.0.1:0")
    await server.start()
    try:
        yield f"127.0.0.1:{port}"
    finally:
        await server.stop(5.0)


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_execute_node_registers_resolves_and_persists_terminal_evidence(
    token_builder: TokenBuilder,
    router_permission_config: RouterConfig,
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
    router_permission_config: RouterConfig,
) -> None:
<<<<<<< HEAD
    monkeypatch.setattr(router_permission_config, "runtime_evidence_v1", True)
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    bundle = _registration_bundle()
    bundle["graph"] = {
        _GRAPH_KEY: {
            "builtin": "dispatcher",
            "router_callbacks": ["reflect"],
        }
    }
    async with _inproc_router_addr(router_permission_config) as addr:
        registered = await _register_manifest(addr, token_builder, bundle)
        assert get_str(registered, "status") == "ok"
        assert graph_registry.has(_QUALIFIED_GRAPH)
        token = _allow_execute_node_token(token_builder)
        client = RouterClient(host=addr, token=token)
        evidence_reader = BrainClient(host=brain_grpc_addr, token=token, tenant_id=_TENANT_ID)
=======
    _patch_unavailable_externals(monkeypatch)
    async with _inproc_router_addr(router_permission_config) as addr:
        await _seed_store_via_register_manifest(addr, token_builder)
        client = RouterClient(host=addr, token=_allow_execute_node_token(token_builder))
>>>>>>> e08f7e97 (fix(shield): close security hardening gaps)
        try:
            payload = await client.execute_node(
                _QUALIFIED_GRAPH,
                "reflect",
                state={
                    "messages": [
                        {"role": "assistant", "content": "prior context"},
                        {"role": "user", "content": "node-only-sensitive-user-prompt"},
                    ]
                },
            )
            assert get_str(payload, "node_name") == "reflect"
            assert get_json_dict(payload, "output") == {}

            traces = await evidence_reader.get_traces(
                tenant_id=_TENANT_ID,
                user_id="user-123",
                agent_id=_QUALIFIED_GRAPH,
            )
            assert len(traces) == 1
            trace = traces[0]
            assert get_str(trace, "graph_name") == _QUALIFIED_GRAPH
            assert get_str(trace, "terminal_status") == "succeeded"
            assert get_str(trace, "terminal_reason") == "verified_success"
            assert get_str(trace, "graph_run_id")
            assert get_str(trace, "payload_digest")
            assert get_str(get_json_dict(trace, "metadata"), "project_id") == _PROJECT_ID
            prompt_evidence = get_json_dict_list(trace, "prompt_evidence")
            assert prompt_evidence == [
                {
                    "role": "user",
                    "redacted_preview": USER_PROMPT_REDACTED_PREVIEW,
                    "redaction_policy_version": "contextunity.prompt-redaction/v1",
                }
            ]
            assert "node-only-sensitive-user-prompt" not in str(trace)
            assert get_str_list(trace, "provenance") == [
                "router:secured-execution",
                "auth:verified-token",
                "auth:delegated-token",
            ]

            denied_token = token_builder.mint_root(
                user_ctx={},
                permissions=("trace:read",),
                project_binding=ProjectBound(_PROJECT_ID),
                allowed_tenants=(_TENANT_ID,),
                user_id="user-123",
                ttl_s=3600.0,
            )
            denied_client = RouterClient(host=addr, token=denied_token)
            try:
                with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                    await denied_client.execute_node(_QUALIFIED_GRAPH, "reflect", state={"messages": []})
            finally:
                await denied_client.close()

            assert (
                len(
                    await evidence_reader.get_traces(
                        tenant_id=_TENANT_ID,
                        user_id="user-123",
                        agent_id=_QUALIFIED_GRAPH,
                    )
                )
                == 1
            )
        finally:
            await client.close()
            await evidence_reader.close()


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_register_manifest_compiles_graph_model_and_attenuates_node_secret_scope(
    token_builder: TokenBuilder,
    router_permission_config: RouterConfig,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Public registration compiles graph model settings into a Shield-scoped LLM RPC."""
    graph_model = "test/manifest-model"
    node_name = "answer"
    secret_scope = f"shield:secrets:read:{_TENANT_ID}/api_keys/{node_name}/model_secret_ref"
    observed_model_keys: list[str] = []
    observed_permissions: list[tuple[str, ...]] = []

    class GraphManifestProvider(BaseLLM):
        """Provider fake beyond the real Router/Shield transport boundary."""

        def __init__(self) -> None:
            super().__init__(provider="test", model_name="manifest-model")

        async def _generate(self, request: ModelRequest) -> ModelResponse:
            del request
            return ModelResponse(text="graph-manifest-model-output", raw_provider=self.provider_info)

        async def _stream(self, request: ModelRequest) -> AsyncIterator[ModelStreamEvent]:
            del request
            yield FinalTextEvent(text="graph-manifest-model-output")

    _ = GraphManifestProvider

    class GraphManifestRegistry:
        """Typed model-creation boundary that records the attenuated node token."""

        def create_llm(
            self,
            key: str,
            *,
            config: RouterConfig | None = None,
            **kwargs: object,
        ) -> BaseLLM:
            del config, kwargs
            observed_model_keys.append(key)
            from contextunity.router.core.context import get_current_access_token

            token = get_current_access_token()
            observed_permissions.append(token.permissions if token is not None else ())
            return GraphManifestProvider()

    from contextunity.router.cortex.compiler.node_executors import llm as llm_module

    runtime_ports = llm_module.LLMNodeRuntimePorts(
        registry=GraphManifestRegistry(),
        events=llm_module.default_llm_node_runtime_ports().events,
    )

    def graph_runtime_ports() -> llm_module.LLMNodeRuntimePorts:
        return runtime_ports

    monkeypatch.setattr(llm_module, "default_llm_node_runtime_ports", graph_runtime_ports)
    monkeypatch.setattr(router_permission_config, "runtime_evidence_v1", False)
    bundle = _registration_bundle()
    bundle["graph"] = {
        _GRAPH_KEY: {
            "config": {
                "model": graph_model,
                "model_secret_ref": "manifest-model-secret-ref",
            },
            "nodes": [{"name": node_name, "type": "llm"}],
            "edges": [
                {"from_node": "__start__", "to_node": node_name},
                {"from_node": node_name, "to_node": "__end__"},
            ],
            "router_callbacks": [node_name],
        }
    }
    token = token_builder.mint_root(
        user_ctx={},
        permissions=(
            "privacy:anonymize",
            "privacy:check_pii",
            "privacy:deanonymize",
            "router:execute_node",
            "shield:secrets:read",
            secret_scope,
        ),
        project_binding=ProjectBound(_PROJECT_ID),
        allowed_tenants=(_TENANT_ID,),
        user_id="user-123",
        ttl_s=3600.0,
    )
    async with _inproc_router_addr(router_permission_config) as addr:
        registered = await _register_manifest(addr, token_builder, bundle)
        assert get_str(registered, "status") == "ok"
        client = RouterClient(host=addr, token=token)
        try:
            response = await client.execute_node(
                _QUALIFIED_GRAPH,
                node_name,
                state={"messages": [{"role": "user", "content": "use graph model"}]},
            )
        finally:
            await client.close()

    assert get_str(response, "node_name") == node_name
    assert observed_model_keys == [graph_model]
    assert len(observed_permissions) == 1
    assert secret_scope in observed_permissions[0]


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_execute_node_persists_canonical_prompt_evidence_idempotently(
    token_builder: TokenBuilder,
    router_permission_config: RouterConfig,
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(router_permission_config, "runtime_evidence_v1", True)
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    assert RuntimeRunRecorder.__module__ == ("contextunity.router.modules.observability.runtime_run_recorder")
    writer = _RetryAfterCommitTerminalWriter()
    defaults = default_dispatcher_execution_ports()

    def resolve(
        graph_name: str,
        tenant_id: str,
        project_graphs: ProjectGraphMap,
    ) -> ResolvedGraph:
        assert graph_name == _QUALIFIED_GRAPH
        assert tenant_id == _TENANT_ID
        assert _PROJECT_ID in project_graphs
        return ResolvedGraph(_QUALIFIED_GRAPH, _PromptEvidenceGraph())

    ports = DispatcherExecutionPorts(
        access=defaults.access,
        resolve_graph=resolve,
        terminal_writer=writer.write,
    )
    bundle = _registration_bundle()
    bundle["graph"] = {
        _GRAPH_KEY: {
            "builtin": "dispatcher",
            "router_callbacks": [_PROMPT_EVIDENCE_NODE],
        }
    }
    async with _inproc_router_addr(
        router_permission_config,
        dispatcher=DispatcherService(execution_ports=ports),
    ) as addr:
        registered = await _register_manifest(addr, token_builder, bundle)
        assert get_str(registered, "status") == "ok"
        token = _allow_execute_node_token(token_builder)
        client = RouterClient(host=addr, token=token)
        evidence_reader = BrainClient(host=brain_grpc_addr, token=token, tenant_id=_TENANT_ID)
        try:
            payload = await client.execute_node(
                _QUALIFIED_GRAPH,
                _PROMPT_EVIDENCE_NODE,
                state={"messages": [{"role": "user", "content": "sensitive direct-node prompt"}]},
            )
            assert get_str(payload, "node_name") == _PROMPT_EVIDENCE_NODE
            assert get_json_dict(payload, "output") == {"answer": "node-ok"}
            assert isinstance(payload.get("execution_ms"), (int, float))
            assert writer.calls == 2

            traces = await evidence_reader.get_traces(
                tenant_id=_TENANT_ID,
                user_id="user-123",
                agent_id=_QUALIFIED_GRAPH,
            )
            assert len(traces) == 1
            trace = traces[0]
            assert get_json_dict_list(trace, "prompt_evidence") == [
                {
                    "role": "user",
                    "redacted_preview": USER_PROMPT_REDACTED_PREVIEW,
                    "redaction_policy_version": "contextunity.prompt-redaction/v1",
                },
                {
                    "role": "system",
                    "redacted_preview": "",
                    "redaction_policy_version": "contextunity.prompt-redaction/v1",
                    "prompt_ref": "src/prompts.py::SYSTEM",
                    "prompt_version": "deadbeef",
                },
            ]
            assert "sensitive direct-node prompt" not in str(trace)
            assert get_str_list(trace, "provenance") == [
                "router:secured-execution",
                "auth:verified-token",
                "auth:delegated-token",
            ]
        finally:
            await client.close()
            await evidence_reader.close()


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_execute_node_gate_off_preserves_response_without_terminal_evidence(
    token_builder: TokenBuilder,
    router_permission_config: RouterConfig,
    brain_grpc_addr: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(router_permission_config, "runtime_evidence_v1", False)
    monkeypatch.setattr(get_core_config(), "brain_url", brain_grpc_addr)
    bundle = _registration_bundle()
    bundle["graph"] = {
        _GRAPH_KEY: {
            "builtin": "dispatcher",
            "router_callbacks": ["reflect"],
        }
    }
    async with _inproc_router_addr(router_permission_config) as addr:
        registered = await _register_manifest(addr, token_builder, bundle)
        assert get_str(registered, "status") == "ok"
        token = _allow_execute_node_token(token_builder)
        client = RouterClient(host=addr, token=token)
        evidence_reader = BrainClient(host=brain_grpc_addr, token=token, tenant_id=_TENANT_ID)
        try:
            payload = await client.execute_node(
                _QUALIFIED_GRAPH,
                "reflect",
                state={"messages": [{"role": "user", "content": "gate-off prompt"}]},
            )
            assert get_str(payload, "node_name") == "reflect"
            assert get_json_dict(payload, "output") == {}
            assert isinstance(payload.get("execution_ms"), (int, float))
            assert (
                await evidence_reader.get_traces(
                    tenant_id=_TENANT_ID,
                    user_id="user-123",
                    agent_id=_QUALIFIED_GRAPH,
                )
                == []
            )
        finally:
            await client.close()
            await evidence_reader.close()


@pytest.mark.asyncio
@pytest.mark.integration_live
async def test_register_manifest_replays_from_live_redis_ssot(
    monkeypatch: pytest.MonkeyPatch,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
) -> None:
    """A fresh Router process replays a public registration from Compose Redis."""
    project_id = _PROJECT_ID
    bundle = _registration_bundle()

    monkeypatch.setattr(router_permission_config.redis, "enabled", True)
    monkeypatch.setattr(router_permission_config.redis, "url", "redis://127.0.0.1:6379/15")

    store = await open_registration_redis_store()
    assert store is not None
    try:
        await store.remove(project_id)
        async with _inproc_router_addr(router_permission_config) as first_addr:
            first = await _register_manifest(first_addr, token_builder, bundle)
        assert get_str(first, "status") == "ok"
        assert first.get("hash_matched") is False
        assert await store.read_hash(project_id)
        assert await store.load_payload(store.project_key(project_id)) is not None

        async with _inproc_router_addr(router_permission_config) as replay_addr:
            replay = await _register_manifest(replay_addr, token_builder, bundle)
        assert get_str(replay, "status") == "ok"
        assert replay.get("hash_matched") is True
        assert get_str(replay, "graph") == _GRAPH_KEY
    finally:
        await store.remove(project_id)
        await store.close()


@pytest.mark.asyncio
@pytest.mark.integration_live
async def test_failed_public_reregistration_preserves_live_redis_ssot(
    monkeypatch: pytest.MonkeyPatch,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
) -> None:
    """A failed public replacement leaves the prior Redis registration replayable."""
    project_id = f"{_PROJECT_ID}-rollback-{uuid4().hex}"
    set_signing_backend(HmacBackend(project_id, "test-secret-1234"))
    baseline_bundle = _registration_bundle()
    baseline_bundle["project_id"] = project_id
    failed_bundle = dict(baseline_bundle)
    graph_raw = baseline_bundle.get("graph")
    assert is_json_dict(graph_raw)
    baseline_graph = graph_raw.get(_GRAPH_KEY)
    assert is_json_dict(baseline_graph)
    failed_bundle["graph"] = {
        _GRAPH_KEY: baseline_graph,
        "broken": {"template": "yaml:not-a-real-template"},
    }

    monkeypatch.setattr(router_permission_config.redis, "enabled", True)
    monkeypatch.setattr(router_permission_config.redis, "url", "redis://127.0.0.1:6379/15")

    store = await open_registration_redis_store()
    assert store is not None
    try:
        await store.remove(project_id)
        async with _inproc_router_addr(router_permission_config) as first_addr:
            initial = await _register_manifest(first_addr, token_builder, baseline_bundle)
            assert get_str(initial, "status") == "ok"

            with pytest.raises(grpc.aio.AioRpcError):
                await _register_manifest(first_addr, token_builder, failed_bundle)

        async with _inproc_router_addr(router_permission_config) as replay_addr:
            replay = await _register_manifest(replay_addr, token_builder, baseline_bundle)

        assert get_str(replay, "status") == "ok"
        assert replay.get("hash_matched") is True
        assert get_str(replay, "graph") == _GRAPH_KEY
    finally:
        await store.remove(project_id)
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("mutation", ["payload-absent", "corrupt-payload"])
@pytest.mark.integration_live
async def test_register_manifest_hash_match_rejects_stale_live_redis_payload(
    mutation: str,
    monkeypatch: pytest.MonkeyPatch,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
) -> None:
    """A hash-accepted request fails closed when Redis changes before replay."""
    monkeypatch.setattr(router_permission_config.redis, "enabled", True)
    monkeypatch.setattr(router_permission_config.redis, "url", "redis://127.0.0.1:6379/15")

    store = await open_registration_redis_store()
    assert store is not None
    raw_redis = redis_asyncio.from_url(router_permission_config.redis.url, decode_responses=True)
    try:
        await store.remove(_PROJECT_ID)
        async with _inproc_router_addr(router_permission_config) as first_addr:
            initial = await _register_manifest(first_addr, token_builder, _registration_bundle())
        assert initial.get("hash_matched") is False
        assert await store.read_hash(_PROJECT_ID)
        key = store.project_key(_PROJECT_ID)
        if mutation == "payload-absent":
            await raw_redis.delete(key)
        else:
            await raw_redis.set(key, "{not-json")

        async with _inproc_router_addr(router_permission_config) as replay_addr:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await _register_manifest(replay_addr, token_builder, _registration_bundle())
            assert exc.value.code() is grpc.StatusCode.FAILED_PRECONDITION
            details = exc.value.details()
            assert details is not None
            assert "CONFIGURATION_ERROR" in details
            assert (await _introspect_registration(replay_addr, token_builder, _PROJECT_ID)).get("projects") == []

        assert await store.load_payload(store.project_key(_PROJECT_ID)) is None
        assert await store.read_hash(_PROJECT_ID) is None
    finally:
        await store.remove(_PROJECT_ID)
        await raw_redis.aclose()
        await store.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("invalid_default", "invalid_second_graph", "mismatched_project"),
    [(None, False, False), (7, False, False), ("unknown", False, False), (None, True, False), (None, False, True)],
)
@pytest.mark.integration_live
async def test_register_manifest_hash_match_rejects_restored_invalid_default(
    invalid_default: str | int | None,
    invalid_second_graph: bool,
    mismatched_project: bool,
    monkeypatch: pytest.MonkeyPatch,
    router_permission_config: RouterConfig,
    token_builder: TokenBuilder,
) -> None:
    """Redis replay rejects invalid graphs/defaults or project identity without mutation."""
    monkeypatch.setattr(router_permission_config.redis, "enabled", True)
    monkeypatch.setattr(router_permission_config.redis, "url", "redis://127.0.0.1:6379/15")

    bundle = _registration_bundle()
    foreign_project = "foreign-live-redis-project"
    graph: JsonDict = {"first": {"builtin": "dispatcher"}, "second": {"builtin": "dispatcher"}}
    if mismatched_project:
        request_bundle = bundle
    else:
        bundle["graph"] = graph
    if invalid_second_graph:
        bundle["default_graph"] = "first"
        graph["second"] = "invalid-entry"
        request_bundle = bundle
    elif invalid_default is None:
        del bundle["default_graph"]
        request_bundle = bundle
    else:
        bundle["default_graph"] = invalid_default
        request_bundle: JsonDict = {**bundle, "default_graph": str(invalid_default)}
    persisted_bundle: dict[str, object] = {key: value for key, value in bundle.items()}
    if mismatched_project:
        persisted_bundle["project_id"] = foreign_project
    request_hash_payload: dict[str, object] = {key: value for key, value in request_bundle.items()}
    manifest_hash = compute_registration_bundle_hash(request_hash_payload)
    persisted_bundle["__registration_hash"] = manifest_hash

    store = await open_registration_redis_store()
    assert store is not None
    try:
        await store.remove(_PROJECT_ID)
        await store.persist_registration_atomic(
            _PROJECT_ID,
            persisted_bundle,
            manifest_hash=manifest_hash,
        )
        if mismatched_project:
            await store.persist(foreign_project, {**persisted_bundle, "project_id": foreign_project})
        registry_keys_before = graph_registry.list_keys()

        async with _inproc_router_addr(router_permission_config) as replay_addr:
            with pytest.raises(grpc.aio.AioRpcError) as exc:
                await _register_manifest(replay_addr, token_builder, request_bundle)
            assert exc.value.code() is grpc.StatusCode.FAILED_PRECONDITION
            details = exc.value.details()
            assert details is not None
            assert "CONFIGURATION_ERROR" in details
            assert (await _introspect_registration(replay_addr, token_builder, _PROJECT_ID)).get("projects") == []

        assert graph_registry.list_keys() == registry_keys_before
        assert await store.load_payload(store.project_key(_PROJECT_ID)) is None
        assert await store.read_hash(_PROJECT_ID) is None
        if mismatched_project:
            assert await store.load_payload(store.project_key(foreign_project)) is not None
    finally:
        await store.remove(_PROJECT_ID)
        await store.remove(foreign_project)
        await store.close()


@pytest.mark.asyncio
@pytest.mark.inproc
async def test_fault_spool_disposition_requires_admin_write(
    router_grpc_addr: str,
    deny_token_no_service_perms: ContextToken,
) -> None:
    client = RouterClient(host=router_grpc_addr, token=deny_token_no_service_perms)
    try:
        with pytest.raises(PlatformServiceError) as exc:
            await client.discard_fault_spool_record(
                record_id=UUID("00000000-0000-0000-0000-000000000001"),
                disposition_id="operator:discard:1",
                reason_code="operator.not_replayable",
            )
        assert "PERMISSION_DENIED" in str(exc.value)
    finally:
        await client.close()
