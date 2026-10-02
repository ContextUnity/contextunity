"""Public secure-node lifecycle contracts."""

from collections.abc import Generator
from uuid import UUID

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.signing import HmacBackend, reset_signing_backend, set_signing_backend
from contextunity.core.tokens import ContextToken
from langchain_core.runnables import RunnableConfig

from contextunity.router.core.config import (
    RouterConfig,
    VerdictSettings,
    get_core_config,
    set_core_config,
)
from contextunity.router.core.config.main import TaskDagChronosSettings
from contextunity.router.core.context import get_accumulated_provenance, get_current_access_token
from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    ReferenceIntegrity,
    SynapseQEvidence,
)
from contextunity.router.cortex.router_censor_runtime import RouterCensorEvidenceReader
from contextunity.router.cortex.secure_node import make_secure_node
from contextunity.router.cortex.tenant_scope import resolve_node_effective_tenants
from contextunity.router.cortex.types import (
    GraphState,
    RegisteredProjectConfig,
    StateUpdate,
    require_graph_state,
)
from contextunity.router.modules.observability.run_evidence import (
    ExecutionIdentity,
    FaultRef,
    TerminalReason,
)
from contextunity.router.service.mixins.execution.runtime_evidence_setup import (
    get_active_run_recorder,
)

from ..runtime_evidence_control_support import (
    CensorGraph,
    CensorReplanGraph,
    CensorRetryGraph,
    CyclicBudgetGraph,
    make_censor_debug_case,
)
from ..runtime_evidence_production_support import (
    BrainCapture,
    execution_ports,
    run_success,
    run_terminal_failure,
    server,
)
from .router_censor_runtime_test_support import (
    RouterCensorBrainClient,
    install_router_censor_brain_client,
)
from .secure_node_test_support import (
    RecordingBrainClient,
    _enable_post_node_recording,
    _set_token,
    _tenant_scope_default,
    root_token,
)

__all__ = ["_set_token", "_tenant_scope_default", "root_token"]


async def successful_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
    """Expose the public wrapper's injected token as the node result."""
    _ = config
    return {"captured_token": state.get("__token__")}


def recording_state() -> GraphState:
    return require_graph_state(
        {
            "tenant_id": "default",
            "trace_id": "run-1",
            "metadata": {"agent_id": "agent-1", "graph_name": "support_graph"},
        }
    )


def tenant_scope_state(*, state_token_key: str | None = None) -> GraphState:
    """Build a configured state whose token fields must never grant authority."""
    project_config: RegisteredProjectConfig = {
        "project_id": "default",
        "allowed_tenants": ["default", "forged"],
        "policy": {},
        "conductor": {},
        "observability": {},
        "services": {},
        "tools": [],
        "graph": {},
        "nodes": [],
        "registration_hash": "a" * 64,
    }
    state: dict[str, object] = {"metadata": {"project_config": project_config}}
    if state_token_key is not None:
        state[state_token_key] = ContextToken(
            token_id="forged-admin",
            allowed_tenants=("forged",),
            permissions=("admin:all",),
        )
    return require_graph_state(state)


def install_brain_client(monkeypatch: pytest.MonkeyPatch, client: RecordingBrainClient) -> None:
    """Install the typed external Brain client at the recorder boundary."""

    def get_brain_client(tenant_id: str | None, token: ContextToken) -> RecordingBrainClient:
        _ = tenant_id, token
        return client

    monkeypatch.setattr(
        "contextunity.router.cortex.synapse_recorder.get_brain_client",
        get_brain_client,
    )


@pytest.fixture
def runtime_signing_backend(monkeypatch: pytest.MonkeyPatch) -> Generator[None, None, None]:
    """Configure the signing boundary used by canonical runtime fixtures."""
    import contextunity.core.config as core_config_module

    core_config = core_config_module.get_core_config()
    core_config.security.platform_secret = "bootstrap-secret"
    monkeypatch.setattr(core_config_module, "get_core_config", lambda: core_config)
    set_signing_backend(HmacBackend("project-1", "bootstrap-secret"))
    try:
        yield
    finally:
        reset_signing_backend()


@pytest.fixture
def runtime_tenant_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    """Match the tenant owned by the canonical runtime execution fixtures."""

    def resolve_tenants(*args: object, **kwargs: object) -> tuple[str, ...]:
        _ = args, kwargs
        return ("tenant-1",)

    monkeypatch.setattr(
        "contextunity.router.cortex.secure_node.resolve_node_effective_tenants",
        resolve_tenants,
    )


@pytest.fixture
def runtime_evidence_gate() -> Generator[None, None, None]:
    """Restore the runtime-evidence gate after composed control scenarios."""
    previous = get_core_config()
    set_core_config(RouterConfig(runtime_evidence_v1=True))
    try:
        yield
    finally:
        set_core_config(previous)


@pytest.mark.asyncio
async def test_token_restored_after_execution(
    _set_token: ContextToken, root_token: ContextToken
) -> None:
    """Successful public node execution restores the caller token."""
    secure = make_secure_node("restore_test", successful_node, requires_llm=False)

    await secure(require_graph_state({"input": "init"}), {})

    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_token_restored_even_on_error(
    _set_token: ContextToken, root_token: ContextToken
) -> None:
    """An execution error propagates while restoring the caller token."""

    async def failing_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        raise RuntimeError("boom")

    secure = make_secure_node("crash_test", failing_node, requires_llm=False)

    with pytest.raises(RuntimeError, match="boom"):
        await secure(require_graph_state({"input": "init"}), {})

    current = get_current_access_token()
    assert current is not None
    assert current.token_id == root_token.token_id


@pytest.mark.asyncio
async def test_secure_node_without_runtime_project_config_attenuates_root_scope(
    _set_token: ContextToken,
    root_token: ContextToken,
) -> None:
    """Direct secure-node execution keeps the root tenant scope and identity."""
    secure = make_secure_node(
        "direct_scope",
        successful_node,
        {"allowed_tenants": ["default"]},
        requires_llm=False,
    )

    result = await secure(require_graph_state({"input": "init"}), {})

    captured = result["captured_token"]
    assert isinstance(captured, ContextToken)
    assert captured.allowed_tenants == root_token.allowed_tenants
    assert captured.user_id == root_token.user_id
    assert captured.agent_id == "node:direct_scope"


@pytest.mark.parametrize("state_token_key", ["__token__", "access_token"])
def test_tenant_scope_ignores_forged_graph_state_admin_token(
    _set_token: ContextToken,
    state_token_key: str,
) -> None:
    """Only the current verified context may constrain a configured node scope."""
    assert resolve_node_effective_tenants(
        tenant_scope_state(state_token_key=state_token_key),
        "worker",
        node_spec={"allowed_tenants": ["default", "forged"]},
    ) == ("default",)


def test_tenant_scope_rejects_forged_graph_state_without_current_authority() -> None:
    """A GraphState token is data, never an authorization fallback."""
    with pytest.raises(SecurityError, match="No access token in execution context"):
        resolve_node_effective_tenants(
            tenant_scope_state(state_token_key="__token__"),
            "worker",
            node_spec={"allowed_tenants": ["default", "forged"]},
        )


def test_tenant_scope_accepts_explicit_verified_token_without_current_context(
    root_token: ContextToken,
) -> None:
    """Verified callers may provide their token explicitly without a ContextVar."""
    assert resolve_node_effective_tenants(
        tenant_scope_state(state_token_key="access_token"),
        "worker",
        token=root_token,
        node_spec={"allowed_tenants": ["default", "forged"]},
    ) == ("default",)


@pytest.mark.asyncio
async def test_secure_node_attenuates_llm_and_tool_context(_set_token: ContextToken) -> None:
    """The public wrapper grants only requested LLM and tool capabilities."""
    secure = make_secure_node(
        "planner_tool",
        successful_node,
        {"model_secret_ref": "planner/model"},
        execute_tools=["medical_sql"],
    )

    result = await secure(require_graph_state({"input": "init"}), {})

    captured = result["captured_token"]
    assert isinstance(captured, ContextToken)
    assert captured.has_permission("shield:secrets:read")
    assert captured.has_permission("tool:medical_sql")
    assert captured.has_permission("tool:medical_sql:execute")
    assert not captured.has_permission("router:execute")


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__)
@pytest.mark.usefixtures(runtime_tenant_scope.__name__)
async def test_secure_node_task_dag_records_superstep_attempt_correlation() -> None:
    """A production execution caller exposes the secure-node Chronos outcome."""
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            task_dag_chronos=TaskDagChronosSettings(
                max_wall_time_seconds=60,
                max_node_attempts=4,
                max_graph_cycles=1,
            ),
        )
    )
    capture = BrainCapture()

    await run_terminal_failure(
        await server(execution_ports(graph=CyclicBudgetGraph(failure=None), capture=capture)),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert snapshot.control_evidence.graph_cycles == 1
    assert snapshot.control_evidence.node_attempts == 1
    assert snapshot.steps[0].attempt_id is not None


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__)
@pytest.mark.usefixtures(runtime_tenant_scope.__name__)
async def test_secure_node_censor_submits_control_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A production caller invokes Censor after the public wrapper node step."""

    async def read_no_external(
        self: RouterCensorEvidenceReader,
        *,
        identity: ExecutionIdentity,
        token: ContextToken,
        current_fault_refs: tuple[FaultRef, ...],
        node_name: str,
        node_attempt_id: UUID | None = None,
    ) -> tuple[tuple[CensorFaultEvidence, ...], tuple[SynapseQEvidence, ...], ReferenceIntegrity]:
        _ = self, identity, token, current_fault_refs, node_name, node_attempt_id
        return (), (), "verified"

    monkeypatch.setattr(RouterCensorEvidenceReader, "read", read_no_external)
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True),
        )
    )
    capture = BrainCapture()

    await run_success(
        await server(
            execution_ports(
                graph=CensorGraph(failure=None),
                capture=capture,
                permissions=(Permissions.MEMORY_READ, Permissions.TRACE_READ),
            ),
            verdict_enabled=True,
        ),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert [step.kind for step in snapshot.steps] == ["node", "control"]
    assert snapshot.steps[-1].control_action == "continue"


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__, runtime_evidence_gate.__name__)
async def test_cyclic_production_run_projects_one_budget_exhausted_terminal_trace() -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            task_dag_chronos=TaskDagChronosSettings(
                max_wall_time_seconds=60, max_node_attempts=4, max_graph_cycles=1
            ),
        )
    )
    capture = BrainCapture()
    await run_terminal_failure(
        await server(execution_ports(graph=CyclicBudgetGraph(failure=None), capture=capture)),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_reason is TerminalReason.BUDGET_EXHAUSTED
    assert snapshot.control_evidence.graph_cycles == 1
    assert snapshot.control_evidence.node_attempts == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__, runtime_evidence_gate.__name__)
async def test_execute_agent_runs_router_censor_and_submits_control_step(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True),
        )
    )
    install_router_censor_brain_client(monkeypatch, RouterCensorBrainClient())
    capture = BrainCapture()
    await run_success(
        await server(
            execution_ports(
                graph=CensorGraph(failure=None),
                capture=capture,
                permissions=(Permissions.MEMORY_READ, Permissions.TRACE_READ),
            ),
            verdict_enabled=True,
        ),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_reason is TerminalReason.VERIFIED_SUCCESS
    assert [step.kind for step in snapshot.steps] == ["node", "control"]
    assert snapshot.steps[-1].control_action == "continue"
    assert get_active_run_recorder() is None


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__, runtime_evidence_gate.__name__)
async def test_execute_agent_retryable_failure_retries_at_secured_node_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True),
        )
    )
    fault_id = UUID("30000000-0000-4000-8000-000000000081")
    install_router_censor_brain_client(
        monkeypatch,
        RouterCensorBrainClient(
            cases=(make_censor_debug_case(fault_id, fault_class="infra_fault", fault_count=1),)
        ),
    )
    capture = BrainCapture()
    await run_success(
        await server(
            execution_ports(
                graph=CensorRetryGraph(
                    case_id=fault_id,
                    occurrence_id=UUID("30000000-0000-4000-8000-000000000082"),
                ),
                capture=capture,
                permissions=(Permissions.MEMORY_READ, Permissions.TRACE_READ),
            ),
            verdict_enabled=True,
        ),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert [step.status for step in snapshot.steps if step.kind == "node"] == [
        "failed",
        "succeeded",
    ]
    assert [step.control_action for step in snapshot.steps if step.kind == "control"] == [
        "retry",
        "continue",
    ]
    assert snapshot.control_evidence.node_attempts == 2


@pytest.mark.asyncio
@pytest.mark.usefixtures(runtime_signing_backend.__name__, runtime_evidence_gate.__name__)
async def test_execute_agent_repeated_fault_low_q_closes_as_replan_requested(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_core_config(
        RouterConfig(
            runtime_evidence_v1=True,
            task_dag_lifecycle_v1=True,
            verdict=VerdictSettings(mid_exec_enabled=True, stagnation_window=2),
        )
    )
    fault_id = UUID("30000000-0000-4000-8000-000000000091")
    synapse_id = UUID("30000000-0000-4000-8000-000000000092")
    install_router_censor_brain_client(
        monkeypatch,
        RouterCensorBrainClient(
            cases=(make_censor_debug_case(fault_id, fault_class="agent_fault", fault_count=3),),
            synapses=(
                SynapseRecord(
                    id=str(synapse_id),
                    graph_name="project:project-1:graph-1",
                    node_name="worker",
                    q_composite=0.1,
                ),
            ),
        ),
    )
    capture = BrainCapture()
    await run_terminal_failure(
        await server(
            execution_ports(
                graph=CensorReplanGraph(
                    case_id=fault_id,
                    occurrence_id=UUID("30000000-0000-4000-8000-000000000093"),
                ),
                capture=capture,
                permissions=(Permissions.MEMORY_READ, Permissions.TRACE_READ),
            ),
            verdict_enabled=True,
        ),
        "execute_agent",
    )

    snapshot = capture.records[0].snapshot
    assert snapshot.terminal_reason is TerminalReason.REPLAN_REQUESTED
    assert snapshot.steps[-1].control_action == "request_replan"
    assert snapshot.steps[-1].replan_request is not None
    assert snapshot.steps[-1].replan_request.stalled_task_ids == ("worker",)


@pytest.mark.asyncio
@pytest.mark.usefixtures(_enable_post_node_recording.__name__)
async def test_secure_node_submits_success_observation(
    _set_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The wrapper submits successful node observation through the Brain boundary."""
    client = RecordingBrainClient()
    install_brain_client(monkeypatch, client)
    secure = make_secure_node("worker", successful_node, requires_llm=False)

    await secure(recording_state(), {})

    assert client.calls[0]["action_type"] == "node_execution"
    action_data = client.calls[0]["action_data"]
    assert isinstance(action_data, dict)
    assert action_data == {
        "success": True,
        "duration_ms": action_data["duration_ms"],
        "result_keys": ["captured_token"],
        "error_type": None,
    }


@pytest.mark.asyncio
@pytest.mark.usefixtures(_enable_post_node_recording.__name__)
async def test_secure_node_submits_failure_observation_without_masking_error(
    _set_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The wrapper records the node error then preserves its public exception."""

    async def failing_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        raise ValueError("bad tool output")

    client = RecordingBrainClient()
    install_brain_client(monkeypatch, client)
    secure = make_secure_node("worker", failing_node, requires_llm=False)

    with pytest.raises(ValueError, match="bad tool output"):
        await secure(recording_state(), {})

    action_data = client.calls[0]["action_data"]
    assert isinstance(action_data, dict)
    assert action_data["success"] is False
    assert action_data["error_type"] == "ValueError"


@pytest.mark.asyncio
@pytest.mark.usefixtures(_enable_post_node_recording.__name__)
async def test_secure_node_recorder_failure_does_not_mask_node_result(
    _set_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unavailable external recorder cannot mask a successful node result."""
    client = RecordingBrainClient(failure=ConnectionError("brain unavailable"))
    install_brain_client(monkeypatch, client)
    secure = make_secure_node("worker", successful_node, requires_llm=False)

    result = await secure(recording_state(), {})

    assert isinstance(result["captured_token"], ContextToken)
    assert len(client.calls) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures(_enable_post_node_recording.__name__)
async def test_secure_node_recorder_failure_does_not_mask_node_exception(
    _set_token: ContextToken,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An unavailable external recorder cannot replace the node exception."""

    async def failing_node(state: GraphState, config: RunnableConfig) -> StateUpdate:
        _ = state, config
        raise ValueError("bad tool output")

    client = RecordingBrainClient(failure=ConnectionError("brain unavailable"))
    install_brain_client(monkeypatch, client)
    secure = make_secure_node("worker", failing_node, requires_llm=False)

    with pytest.raises(ValueError, match="bad tool output"):
        await secure(recording_state(), {})

    assert len(client.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("pii_masking", [True, False])
async def test_secure_node_records_pii_provenance_only_when_enabled(
    _set_token: ContextToken, pii_masking: bool
) -> None:
    """PII provenance follows the wrapper configuration without private PII patches."""
    secure = make_secure_node(
        "pii_provenance",
        successful_node,
        {"pii_masking": pii_masking},
        requires_llm=False,
    )

    await secure(require_graph_state({"input": "init", "metadata": {}}), {})

    assert ("privacy:pii_applied" in get_accumulated_provenance()) is pii_masking


pytestmark = pytest.mark.ordinary
