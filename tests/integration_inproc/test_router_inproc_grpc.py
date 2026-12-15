"""In-process Router ExecuteNode through the production registration and Brain boundaries."""

from __future__ import annotations

from uuid import UUID, uuid4

import grpc
import pytest
from contextunity.core.exceptions import PlatformServiceError
from contextunity.core.sdk.payload import get_json_dict, get_json_dict_list, get_str, get_str_list
from contextunity.core.sdk.types import USER_PROMPT_REDACTED_PREVIEW
from contextunity.core.types import JsonDict
from contextunity.router.core.registry import graph_registry
from contextunity.router.modules.observability.runtime_run_recorder import RuntimeRunRecorder
from redis import asyncio as redis_asyncio

from tests.integration_inproc.router import harness as rh

pytestmark = pytest.mark.asyncio

_QUALIFIED_GRAPH = f"project:{rh.DEFAULT_PROJECT_ID}:{rh.DEFAULT_GRAPH_KEY}"
_FOREIGN_PROJECT = "foreign-live-redis-project"
_PROVENANCE = ["router:secured-execution", "auth:verified-token", "auth:delegated-token"]
_USER_PROMPT_EVIDENCE: JsonDict = {
    "role": "user",
    "redacted_preview": USER_PROMPT_REDACTED_PREVIEW,
    "redaction_policy_version": "contextunity.prompt-redaction/v1",
}
_TWO_GRAPHS = rh.ManifestBundleBuilder().with_graphs(
    {"first": {"builtin": "dispatcher"}, "second": {"builtin": "dispatcher"}}
)
_INVALID_SECOND = _TWO_GRAPHS.with_default_graph("first").with_graph("second", "invalid-entry")
_NO_DEFAULT = rh.ManifestBundleBuilder().without_default_graph()


async def _capture_live_replay_failure(bundle: rh.ManifestBundleBuilder) -> tuple[grpc.aio.AioRpcError | None, object]:
    async with rh.RouterHarness(redis_mode="live") as replay_harness:
        rpc_error: grpc.aio.AioRpcError | None = None
        try:
            await replay_harness.register_manifest(bundle)
        except grpc.aio.AioRpcError as exc:
            rpc_error = exc
        return rpc_error, (await replay_harness.introspect_registrations(rh.DEFAULT_PROJECT_ID)).get("projects")


@pytest.mark.inproc
async def test_execute_node_registers_resolves_and_persists_terminal_evidence(brain_grpc_addr: str) -> None:
    bundle = rh.ManifestBundleBuilder().with_callbacks(rh.DEFAULT_GRAPH_KEY, "reflect")
    messages = [
        {"role": "assistant", "content": "prior context"},
        {"role": "user", "content": "node-only-sensitive-user-prompt"},
    ]
    async with rh.RouterHarness(runtime_evidence_v1=True, brain_url=brain_grpc_addr) as harness:
        assert get_str(await harness.register_manifest(bundle), "status") == "ok"
        assert graph_registry.has(_QUALIFIED_GRAPH)
        token = harness.token("executor")
        async with harness.client(token=token) as client:
            payload = await client.execute_node(_QUALIFIED_GRAPH, "reflect", state={"messages": messages})
        assert get_str(payload, "node_name") == "reflect" and get_json_dict(payload, "output") == {}
        traces = await harness.read_traces(agent_id=_QUALIFIED_GRAPH, token=token)
        assert len(traces) == 1
        trace = traces[0]
        assert get_str(trace, "graph_name") == _QUALIFIED_GRAPH
        assert (
            get_str(trace, "terminal_status") == "succeeded" and get_str(trace, "terminal_reason") == "verified_success"
        )
        assert get_str(trace, "graph_run_id") and get_str(trace, "payload_digest")
        assert get_str(get_json_dict(trace, "metadata"), "project_id") == rh.DEFAULT_PROJECT_ID
        assert get_json_dict_list(trace, "prompt_evidence") == [_USER_PROMPT_EVIDENCE]
        assert "node-only-sensitive-user-prompt" not in str(trace)
        assert get_str_list(trace, "provenance") == _PROVENANCE
        async with harness.client("denied", extra_permissions=("trace:read",)) as denied:
            with pytest.raises(PlatformServiceError, match="PERMISSION_DENIED"):
                await denied.execute_node(_QUALIFIED_GRAPH, "reflect", state={"messages": []})
        assert len(await harness.read_traces(agent_id=_QUALIFIED_GRAPH, token=token)) == 1


@pytest.mark.inproc
async def test_register_manifest_compiles_graph_model_and_attenuates_node_secret_scope() -> None:
    """Public registration compiles graph model settings into a Shield-scoped LLM RPC."""
    graph_model, node_name = "test/manifest-model", "answer"
    secret_scope = f"shield:secrets:read:{rh.DEFAULT_TENANT_ID}/api_keys/{node_name}/model_secret_ref"
    registry = rh.StaticModelRegistry()
    spec: JsonDict = {
        "config": {"model": graph_model, "model_secret_ref": "manifest-model-secret-ref"},
        "nodes": [{"name": node_name, "type": "llm"}],
        "edges": [{"from_node": "__start__", "to_node": node_name}, {"from_node": node_name, "to_node": "__end__"}],
        "router_callbacks": [node_name],
    }
    bundle = rh.ManifestBundleBuilder().with_graph(rh.DEFAULT_GRAPH_KEY, spec, replace_graphs=True)
    async with rh.RouterHarness(runtime_evidence_v1=False, model_registry=registry) as harness:
        assert get_str(await harness.register_manifest(bundle), "status") == "ok"
        async with harness.client("executor", extra_permissions=("shield:secrets:read", secret_scope)) as client:
            response = await client.execute_node(
                _QUALIFIED_GRAPH, node_name, state={"messages": [{"role": "user", "content": "use graph model"}]}
            )
    assert get_str(response, "node_name") == node_name
    assert registry.observed_model_keys == [graph_model]
    assert len(registry.observed_permissions) == 1 and secret_scope in registry.observed_permissions[0]


@pytest.mark.inproc
async def test_execute_node_persists_canonical_prompt_evidence_idempotently(brain_grpc_addr: str) -> None:
    assert RuntimeRunRecorder.__module__ == "contextunity.router.modules.observability.runtime_run_recorder"
    graph, writer = rh.PromptEvidenceGraph(), rh.RetryAfterCommitTerminalWriter()
    bundle = rh.ManifestBundleBuilder().with_callbacks(rh.DEFAULT_GRAPH_KEY, graph.node_name)
    ports = graph.execution_ports(terminal_writer=writer.write)
    async with rh.RouterHarness(runtime_evidence_v1=True, brain_url=brain_grpc_addr, execution_ports=ports) as harness:
        assert get_str(await harness.register_manifest(bundle), "status") == "ok"
        token = harness.token("executor")
        async with harness.client(token=token) as client:
            payload = await client.execute_node(
                _QUALIFIED_GRAPH,
                graph.node_name,
                state={"messages": [{"role": "user", "content": "sensitive direct-node prompt"}]},
            )
        traces = await harness.read_traces(agent_id=_QUALIFIED_GRAPH, token=token)
    assert get_str(payload, "node_name") == graph.node_name
    assert get_json_dict(payload, "output") == {"answer": "node-ok"}
    assert isinstance(payload.get("execution_ms"), (int, float)) and writer.calls == 2
    assert len(graph.resolutions) == 1 and graph.resolutions[0][:2] == (_QUALIFIED_GRAPH, rh.DEFAULT_TENANT_ID)
    assert rh.DEFAULT_PROJECT_ID in graph.resolutions[0][2] and len(traces) == 1
    expected_system = {
        "role": "system",
        "redacted_preview": "",
        "redaction_policy_version": "contextunity.prompt-redaction/v1",
        "prompt_ref": "src/prompts.py::SYSTEM",
        "prompt_version": "deadbeef",
    }
    assert get_json_dict_list(traces[0], "prompt_evidence") == [_USER_PROMPT_EVIDENCE, expected_system]
    assert "sensitive direct-node prompt" not in str(traces[0]) and get_str_list(traces[0], "provenance") == _PROVENANCE


@pytest.mark.inproc
async def test_execute_node_gate_off_preserves_response_without_terminal_evidence(brain_grpc_addr: str) -> None:
    bundle = rh.ManifestBundleBuilder().with_callbacks(rh.DEFAULT_GRAPH_KEY, "reflect")
    async with rh.RouterHarness(runtime_evidence_v1=False, brain_url=brain_grpc_addr) as harness:
        assert get_str(await harness.register_manifest(bundle), "status") == "ok"
        token = harness.token("executor")
        async with harness.client(token=token) as client:
            payload = await client.execute_node(
                _QUALIFIED_GRAPH, "reflect", state={"messages": [{"role": "user", "content": "gate-off prompt"}]}
            )
        traces = await harness.read_traces(agent_id=_QUALIFIED_GRAPH, token=token)
    assert get_str(payload, "node_name") == "reflect" and get_json_dict(payload, "output") == {}
    assert isinstance(payload.get("execution_ms"), (int, float)) and traces == []


@pytest.mark.integration_live
async def test_register_manifest_replays_from_live_redis_ssot() -> None:
    """A fresh Router process replays a public registration from Compose Redis."""
    bundle = rh.ManifestBundleBuilder()
    async with rh.live_registration_store(rh.DEFAULT_PROJECT_ID) as store:
        async with rh.RouterHarness(redis_mode="live") as first_harness:
            first = await first_harness.register_manifest(bundle)
        assert get_str(first, "status") == "ok" and first.get("hash_matched") is False
        assert await store.read_hash(rh.DEFAULT_PROJECT_ID)
        assert await store.load_payload(store.project_key(rh.DEFAULT_PROJECT_ID)) is not None
        async with rh.RouterHarness(redis_mode="live") as replay_harness:
            replay = await replay_harness.register_manifest(bundle)
        assert get_str(replay, "status") == "ok" and replay.get("hash_matched") is True
        assert get_str(replay, "graph") == rh.DEFAULT_GRAPH_KEY


@pytest.mark.integration_live
async def test_failed_public_reregistration_preserves_live_redis_ssot() -> None:
    """A failed public replacement leaves the prior Redis registration replayable."""
    project_id = f"{rh.DEFAULT_PROJECT_ID}-rollback-{uuid4().hex}"
    baseline = rh.ManifestBundleBuilder(project_id=project_id)
    failed = baseline.with_graph("broken", {"template": "yaml:not-a-real-template"})
    async with rh.live_registration_store(project_id):
        async with rh.RouterHarness(project_id=project_id, redis_mode="live") as first_harness:
            assert get_str(await first_harness.register_manifest(baseline), "status") == "ok"
            with pytest.raises(grpc.aio.AioRpcError):
                await first_harness.register_manifest(failed)
        async with rh.RouterHarness(project_id=project_id, redis_mode="live") as replay_harness:
            replay = await replay_harness.register_manifest(baseline)
        assert get_str(replay, "status") == "ok" and replay.get("hash_matched") is True
        assert get_str(replay, "graph") == rh.DEFAULT_GRAPH_KEY


@pytest.mark.parametrize("mutation", ["payload-absent", "corrupt-payload"])
@pytest.mark.integration_live
async def test_register_manifest_hash_match_rejects_stale_live_redis_payload(mutation: str) -> None:
    """A hash-accepted request fails closed when Redis changes before replay."""
    bundle = rh.ManifestBundleBuilder()
    async with (
        redis_asyncio.from_url(rh.DEFAULT_LIVE_REDIS_URL, decode_responses=True) as raw_redis,
        rh.live_registration_store(rh.DEFAULT_PROJECT_ID) as store,
    ):
        async with rh.RouterHarness(redis_mode="live") as first_harness:
            initial = await first_harness.register_manifest(bundle)
        assert initial.get("hash_matched") is False and await store.read_hash(rh.DEFAULT_PROJECT_ID)
        key = store.project_key(rh.DEFAULT_PROJECT_ID)
        await (raw_redis.delete(key) if mutation == "payload-absent" else raw_redis.set(key, "{not-json"))
        rpc_error, projects = await _capture_live_replay_failure(bundle)
        assert rpc_error is not None and rpc_error.code() is grpc.StatusCode.FAILED_PRECONDITION
        details = rpc_error.details()
        assert details is not None and "CONFIGURATION_ERROR" in details and projects == []
        assert await store.load_payload(key) is None and await store.read_hash(rh.DEFAULT_PROJECT_ID) is None


@pytest.mark.parametrize(
    ("persisted", "request_bundle", "mismatched_project"),
    [
        (_TWO_GRAPHS.without_default_graph(), _TWO_GRAPHS.without_default_graph(), False),
        (_TWO_GRAPHS.with_default_graph(7), _TWO_GRAPHS.with_default_graph("7"), False),
        (_TWO_GRAPHS.with_default_graph("unknown"), _TWO_GRAPHS.with_default_graph("unknown"), False),
        (_INVALID_SECOND, _INVALID_SECOND, False),
        (_NO_DEFAULT.with_project(_FOREIGN_PROJECT), _NO_DEFAULT, True),
    ],
)
@pytest.mark.integration_live
async def test_register_manifest_hash_match_rejects_restored_invalid_default(
    persisted: rh.ManifestBundleBuilder,
    request_bundle: rh.ManifestBundleBuilder,
    mismatched_project: bool,
) -> None:
    """Redis replay rejects invalid graphs/defaults or project identity without mutation."""
    manifest_hash = request_bundle.content_hash()
    persisted_payload: dict[str, object] = {**persisted.build(), "__registration_hash": manifest_hash}
    async with rh.live_registration_store(rh.DEFAULT_PROJECT_ID, _FOREIGN_PROJECT) as store:
        await store.persist_registration_atomic(rh.DEFAULT_PROJECT_ID, persisted_payload, manifest_hash=manifest_hash)
        if mismatched_project:
            await store.persist(_FOREIGN_PROJECT, {**persisted_payload, "project_id": _FOREIGN_PROJECT})
        registry_keys_before = graph_registry.list_keys()
        rpc_error, projects = await _capture_live_replay_failure(request_bundle)
        assert rpc_error is not None and rpc_error.code() is grpc.StatusCode.FAILED_PRECONDITION
        details = rpc_error.details()
        assert details is not None and "CONFIGURATION_ERROR" in details and projects == []
        assert graph_registry.list_keys() == registry_keys_before
        assert await store.load_payload(store.project_key(rh.DEFAULT_PROJECT_ID)) is None
        assert await store.read_hash(rh.DEFAULT_PROJECT_ID) is None
        if mismatched_project:
            assert await store.load_payload(store.project_key(_FOREIGN_PROJECT)) is not None


@pytest.mark.inproc
async def test_fault_spool_disposition_requires_admin_write() -> None:
    async with rh.RouterHarness() as harness, harness.client("denied") as client:
        with pytest.raises(PlatformServiceError) as exc:
            await client.discard_fault_spool_record(
                record_id=UUID("00000000-0000-0000-0000-000000000001"),
                disposition_id="operator:discard:1",
                reason_code="operator.not_replayable",
            )
        assert "PERMISSION_DENIED" in str(exc.value)
