from __future__ import annotations

from collections.abc import Callable, Coroutine

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonDict

from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.core.config import RouterConfig, reset_core_config, set_core_config
from contextunity.router.cortex.memory.auto_extract import (
    AutoExtractJob,
    AutoExtractResult,
    ConversationMessage,
    maybe_schedule_auto_extract,
    maybe_schedule_auto_extract_on_user_turn,
    reset_auto_extract_coordinator,
    resolve_auto_extract_policy,
)
from contextunity.router.cortex.memory.auto_extract_policy import ResolvedAutoExtractPolicy
from contextunity.router.cortex.types import GraphState
from contextunity.router.cortex.types.project import ExecutionMetadata, RegisteredProjectConfig

from .memory.auto_extract_runtime_test_support import (
    FailingAutoExtractCoordinator,
    RecordingAutoExtractRuntime,
    RejectingAutoExtractCoordinator,
)
from .memory.auto_extract_test_support import (
    auto_extract_state,
    conversation_ref,
    fixture_extractor,
)

pytest_plugins = ("tests.unit.cortex.memory.auto_extract_fixtures",)


def test_manifest_policy_resolves_rollout_enablement_and_overrides(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    enabled_config.memory.auto_extract.graph_completion.enabled = True
    enabled_config.memory.auto_extract.user_message.enabled = False
    enabled_config.memory.auto_extract.min_messages = 3
    enabled_config.memory.auto_extract.max_cost_usd = 0.001
    set_core_config(enabled_config)
    try:
        project_config: RegisteredProjectConfig = {
            "graph": {
                "chat": {
                    "config": {
                        "memory": {
                            "auto_extract": {
                                "enabled": True,
                                "graph_completion": {"enabled": False},
                                "user_message": {"enabled": True, "cooldown_seconds": 90},
                                "min_messages": 5,
                                "max_cost_usd": 0.005,
                            }
                        }
                    }
                }
            }
        }
        metadata: ExecutionMetadata = {
            "graph_name": "demo:chat",
            "project_config": project_config,
        }
        state = auto_extract_state(
            access_token,
            [],
            metadata=metadata,
        )

        policy = resolve_auto_extract_policy(state=state)

        assert policy.enabled is True
        assert policy.graph_completion_enabled is False
        assert policy.user_message_enabled is True
        assert policy.user_message_cooldown_seconds == 90
        assert policy.min_messages == 5
        assert policy.max_cost_usd == 0.005
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_scheduler_gates_do_not_schedule_emit_or_run(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    enabled_config.memory.auto_extract.min_messages = 3
    set_core_config(enabled_config)
    reset_auto_extract_coordinator()
    try:
        disabled_config: RegisteredProjectConfig = {
            "graph": {"chat": {"config": {"memory": {"auto_extract": {"enabled": False}}}}}
        }
        disabled_metadata: ExecutionMetadata = {
            "graph_name": "demo:chat",
            "project_config": disabled_config,
        }
        short_state = auto_extract_state(
            access_token,
            [ConversationMessage(role="user", content="one message")],
            session_id="short-rollout",
        )
        disabled_state = auto_extract_state(
            access_token,
            [
                ConversationMessage(role="user", content="one"),
                ConversationMessage(role="user", content="two"),
                ConversationMessage(role="user", content="three"),
            ],
            session_id="disabled-rollout",
            metadata=disabled_metadata,
        )

        runtime = RecordingAutoExtractRuntime()
        ports = runtime.ports()
        maybe_schedule_auto_extract(
            state=short_state,
            conversation_record_ref=conversation_ref("short-rollout"),
            ports=ports,
        )
        maybe_schedule_auto_extract(
            state=disabled_state,
            conversation_record_ref=conversation_ref("disabled-rollout"),
            ports=ports,
        )
        await runtime.drain()

        assert runtime.scheduled == []
        assert runtime.terminal_events == []
        assert runtime.run_jobs == []
    finally:
        reset_core_config()
        reset_auto_extract_coordinator()


@pytest.mark.asyncio
async def test_scheduler_rejects_ambiguous_tenant_before_runtime_ports(
    enabled_config: RouterConfig,
) -> None:
    """Ambiguous token scope cannot start background work or external effects."""
    token = TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend", "commerce-pim"],
    )
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime()
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                token,
                [ConversationMessage(role="user", content="Remember dark mode")],
                session_id="ambiguous-tenant",
            ),
            conversation_record_ref=conversation_ref("ambiguous-tenant"),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert runtime.scheduled == []
        assert runtime.terminal_events == []
        assert runtime.run_jobs == []
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_scheduler_routes_tenant_mismatch_to_terminal_port(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """A durable conversation ref from another tenant is rejected via ports."""
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime()
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                access_token,
                [ConversationMessage(role="user", content="Remember dark mode")],
                session_id="tenant-mismatch",
            ),
            conversation_record_ref=conversation_ref("tenant-mismatch", tenant_id="commerce-pim"),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert runtime.run_jobs == []
        assert [event_type for event_type, _ in runtime.terminal_events] == ["policy_rejection"]
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_scheduler_routes_coordination_rejection_to_terminal_port(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """A rejected lease skips extraction through the injected runtime ports."""
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime(coordinator=RejectingAutoExtractCoordinator())
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                access_token,
                [
                    ConversationMessage(role="user", content="one"),
                    ConversationMessage(role="user", content="two"),
                    ConversationMessage(role="user", content="three"),
                ],
                session_id="coordination-rejected",
            ),
            conversation_record_ref=conversation_ref("coordination-rejected"),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert runtime.run_jobs == []
        assert runtime.terminal_events[-1][0] == "router.memory.auto_extract.skipped"
        assert runtime.terminal_events[-1][1]["reason"] == "coordination_rejected"
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_user_turn_append_failure_routes_to_terminal_port(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """An injected append outage reaches the user-turn terminal port."""
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime(append_failure=ConnectionError("append down"))
        maybe_schedule_auto_extract_on_user_turn(
            state=auto_extract_state(
                access_token,
                [ConversationMessage(role="user", content="Remember dark mode")],
                session_id="append-failure",
            ),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert runtime.run_jobs == []
        assert len(runtime.append_calls) == 1
        assert [event_type for event_type, _ in runtime.terminal_events] == [
            "conversation_append_failed"
        ]
        assert runtime.scheduled == []
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_scheduler_emits_terminal_skip_without_running_extraction(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """A disabled trigger remains observable without touching extraction I/O."""
    enabled_config.memory.auto_extract.graph_completion.enabled = False
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime()
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                access_token,
                [
                    ConversationMessage(role="user", content="Remember dark mode"),
                    ConversationMessage(role="user", content="Remember light mode"),
                    ConversationMessage(role="user", content="Remember system theme"),
                ],
                session_id="disabled-trigger",
            ),
            conversation_record_ref=conversation_ref("disabled-trigger"),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert runtime.run_jobs == []
        assert len(runtime.terminal_events) == 1
        event_type, payload = runtime.terminal_events[0]
        assert event_type == "router.memory.auto_extract.skipped"
        assert payload["tenant_id"] == "acme_backend"
        assert payload["reason"] == "trigger_disabled"
        assert payload["trigger"] == "graph_completion"
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_scheduler_uses_injected_runtime_and_releases_failed_run_dedup(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """The public seam preserves policy, scheduled telemetry, and retryability."""
    enabled_config.memory.auto_extract.max_cost_usd = 0.004
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime(run_failure=RuntimeError("extractor unavailable"))
        ports = runtime.ports()
        state = auto_extract_state(
            access_token,
            [
                ConversationMessage(role="user", content="Remember fact: dark mode"),
                ConversationMessage(role="user", content="Remember light mode"),
                ConversationMessage(role="user", content="Remember system theme"),
            ],
            session_id="failed-run-is-retryable",
        )
        record = conversation_ref("failed-run-is-retryable")

        maybe_schedule_auto_extract(state=state, conversation_record_ref=record, ports=ports)
        await runtime.drain()
        runtime.run_failure = None
        maybe_schedule_auto_extract(state=state, conversation_record_ref=record, ports=ports)
        await runtime.drain()

        assert len(runtime.run_jobs) == 2
        assert runtime.run_policies[1].max_cost_usd == 0.004
        assert [event_type for event_type, _ in runtime.terminal_events] == [
            "router.memory.auto_extract.scheduled",
            "auto_extract_failed",
            "router.memory.auto_extract.scheduled",
        ]
        assert runtime.scheduled == []
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_budget_rejection_releases_scheduler_dedup_for_recovered_retry(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    """Budget rejection is terminal before I/O and leaves the lease retryable."""
    from contextunity.router.cortex.memory.auto_extract import run_auto_extract

    from .memory.auto_extract_test_support import RecordingBrainClient

    enabled_config.memory.auto_extract.max_cost_usd = 0.000_000_1
    set_core_config(enabled_config)
    try:
        brain = RecordingBrainClient()

        async def run_with_catalog(
            job: AutoExtractJob,
            *,
            access_token: ContextToken,
            policy: ResolvedAutoExtractPolicy,
            project_config: RegisteredProjectConfig | None,
            federated_binding: FederatedBindingContext | None,
            invocation_state: GraphState,
            emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]],
        ) -> AutoExtractResult:
            return await run_auto_extract(
                job,
                access_token=access_token,
                policy=policy,
                brain_client=brain,
                extractor=fixture_extractor,
                project_config=project_config,
                federated_binding=federated_binding,
                invocation_state=invocation_state,
                emit_terminal_event=emit_terminal_event,
            )

        runtime = RecordingAutoExtractRuntime(run_handler=run_with_catalog)
        state = auto_extract_state(
            access_token,
            [
                ConversationMessage(role="user", content="Remember fact: dark mode"),
                ConversationMessage(role="user", content="Remember light mode"),
                ConversationMessage(role="user", content="Remember system theme"),
            ],
            session_id="budget-retry",
        )
        record = conversation_ref("budget-retry")
        maybe_schedule_auto_extract(
            state=state, conversation_record_ref=record, ports=runtime.ports()
        )
        await runtime.drain()

        assert brain.query_synapses_calls == []
        assert brain.upserts == []
        assert [event_type for event_type, _ in runtime.terminal_events] == [
            "router.memory.auto_extract.scheduled",
            "router.model.rejected",
            "model_selection_failed",
        ]

        enabled_config.memory.auto_extract.max_cost_usd = 1.0
        maybe_schedule_auto_extract(
            state=state, conversation_record_ref=record, ports=runtime.ports()
        )
        await runtime.drain()

        assert len(runtime.run_jobs) == 2
        assert brain.upserts, runtime.terminal_events
        assert [event_type for event_type, _ in runtime.terminal_events][-2:] == [
            "router.model.selected",
            "router.memory.auto_extract.completed",
        ]
    finally:
        reset_core_config()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("failure_phase", "event_type", "run_count"),
    [
        ("acquire", "auto_extract_coordination_unavailable", 0),
        ("complete", "auto_extract_coordination_finalize_failed", 1),
    ],
)
async def test_scheduler_routes_coordination_failures_to_terminal_port(
    enabled_config: RouterConfig,
    access_token: ContextToken,
    failure_phase: str,
    event_type: str,
    run_count: int,
) -> None:
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime(
            coordinator=FailingAutoExtractCoordinator(failure_phase)
        )
        maybe_schedule_auto_extract(
            state=auto_extract_state(
                access_token,
                [
                    ConversationMessage(role="user", content="one"),
                    ConversationMessage(role="user", content="two"),
                    ConversationMessage(role="user", content="three"),
                ],
                session_id=f"coordination-{failure_phase}",
            ),
            conversation_record_ref=conversation_ref(f"coordination-{failure_phase}"),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert len(runtime.run_jobs) == run_count
        assert runtime.terminal_events[-1][0] == event_type
    finally:
        reset_core_config()


@pytest.mark.asyncio
async def test_user_turn_append_port_preserves_public_append_contract(
    enabled_config: RouterConfig,
    access_token: ContextToken,
) -> None:
    set_core_config(enabled_config)
    try:
        runtime = RecordingAutoExtractRuntime()
        maybe_schedule_auto_extract_on_user_turn(
            state=auto_extract_state(
                access_token,
                [ConversationMessage(role="user", content="Remember fact: dark mode")],
                session_id="append-session",
            ),
            ports=runtime.ports(),
        )
        await runtime.drain()

        assert len(runtime.append_calls) == 1
        call = runtime.append_calls[0]
        assert call["tenant_id"] == "acme_backend"
        assert call["user_id"] == "user-1"
        assert call["session_id"] == "append-session"
        assert call["content"] == "Remember fact: dark mode"
        assert str(call["idempotency_key"]).startswith("router:user-turn:")
    finally:
        reset_core_config()


pytestmark = pytest.mark.ordinary
