"""Typed public-port harness for auto-extract scheduler tests."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field

from contextunity.core import ContextToken
from contextunity.core.sdk.conversation import ConversationRecordRef
from contextunity.core.types import JsonDict

from contextunity.router.conductor.types import FederatedBindingContext
from contextunity.router.cortex.memory.auto_extract_contracts import (
    AutoExtractJob,
    AutoExtractResult,
    AutoExtractTrigger,
)
from contextunity.router.cortex.memory.auto_extract_coordination import (
    CoordinationDecision,
    ExtractionCoordinator,
    ExtractionLease,
    InMemoryExtractionCoordinator,
)
from contextunity.router.cortex.memory.auto_extract_policy import ResolvedAutoExtractPolicy
from contextunity.router.cortex.memory.auto_extract_runtime import (
    AutoExtractRunner,
    AutoExtractRuntimePorts,
)
from contextunity.router.cortex.types import GraphState, RegisteredProjectConfig


@dataclass
class RecordingAutoExtractRuntime:
    """Deterministic public runtime collaborator with no external I/O."""

    coordinator: ExtractionCoordinator = field(default_factory=InMemoryExtractionCoordinator)
    run_result: AutoExtractResult = field(default_factory=lambda: {"accepted": 1})
    run_failure: Exception | None = None
    run_handler: AutoExtractRunner | None = None
    append_failure: Exception | None = None
    append_calls: list[dict[str, object]] = field(default_factory=list)
    scheduled: list[Coroutine[object, object, object]] = field(default_factory=list)
    terminal_events: list[tuple[str, JsonDict]] = field(default_factory=list)
    run_jobs: list[AutoExtractJob] = field(default_factory=list)
    run_policies: list[ResolvedAutoExtractPolicy] = field(default_factory=list)

    def ports(self) -> AutoExtractRuntimePorts:
        """Expose the production scheduler's public typed dependency seam."""
        return AutoExtractRuntimePorts(
            schedule_background=self.schedule_background,
            emit_terminal_event=self.emit_terminal_event,
            run_extraction=self.run_extraction,
            coordinator_provider=self.coordinator_provider,
            append_conversation=self.append_conversation,
        )

    def schedule_background(self, coroutine: Coroutine[object, object, object]) -> None:
        """Capture scheduled work until the test explicitly drains it."""
        self.scheduled.append(coroutine)

    async def emit_terminal_event(self, event_type: str, payload: JsonDict) -> None:
        """Record terminal scheduler events without dispatching telemetry."""
        self.terminal_events.append((event_type, payload))

    async def run_extraction(
        self,
        job: AutoExtractJob,
        *,
        access_token: ContextToken,
        policy: ResolvedAutoExtractPolicy,
        project_config: RegisteredProjectConfig | None,
        federated_binding: FederatedBindingContext | None,
        invocation_state: GraphState,
        emit_terminal_event: Callable[[str, JsonDict], Coroutine[object, object, None]],
    ) -> AutoExtractResult:
        """Record a scheduler hand-off and return the configured outcome."""
        self.run_jobs.append(job)
        self.run_policies.append(policy)
        if self.run_failure is not None:
            raise self.run_failure
        if self.run_handler is not None:
            return await self.run_handler(
                job,
                access_token=access_token,
                policy=policy,
                project_config=project_config,
                federated_binding=federated_binding,
                invocation_state=invocation_state,
                emit_terminal_event=emit_terminal_event,
            )
        del access_token, project_config, federated_binding, invocation_state, emit_terminal_event
        return self.run_result

    def coordinator_provider(self) -> ExtractionCoordinator:
        """Return the test-owned coordinator without configuration lookup."""
        return self.coordinator

    async def append_conversation(
        self,
        *,
        tenant_id: str,
        user_id: str,
        session_id: str | None,
        content: str,
        graph_run_id: str | None,
        idempotency_key: str,
        access_token: ContextToken,
    ) -> ConversationRecordRef:
        """Record the public append contract without using a Brain facade patch."""
        self.append_calls.append(
            {
                "tenant_id": tenant_id,
                "user_id": user_id,
                "session_id": session_id,
                "content": content,
                "graph_run_id": graph_run_id,
                "idempotency_key": idempotency_key,
                "access_token": access_token,
            }
        )
        if self.append_failure is not None:
            raise self.append_failure
        from .auto_extract_test_support import conversation_ref

        return conversation_ref(idempotency_key, tenant_id=tenant_id)

    async def drain(self) -> None:
        """Await all scheduled work and leave no pending coroutine behind."""
        while self.scheduled:
            scheduled = self.scheduled
            self.scheduled = []
            await asyncio.gather(*scheduled)


@dataclass
class FailingAutoExtractCoordinator:
    """Inject one recoverable coordination boundary failure."""

    failure_phase: str
    delegate: InMemoryExtractionCoordinator = field(default_factory=InMemoryExtractionCoordinator)

    async def acquire(
        self,
        *,
        trigger: AutoExtractTrigger,
        tenant_id: str,
        user_id: str,
        conversation_hash: str,
        hash_dedup: bool,
        cooldown_seconds: int,
        lease_seconds: int,
    ) -> CoordinationDecision:
        if self.failure_phase == "acquire":
            raise ConnectionError("coordination unavailable")
        return await self.delegate.acquire(
            trigger=trigger,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_hash=conversation_hash,
            hash_dedup=hash_dedup,
            cooldown_seconds=cooldown_seconds,
            lease_seconds=lease_seconds,
        )

    async def complete(self, lease: ExtractionLease, *, success: bool) -> bool:
        if self.failure_phase == "complete":
            raise ConnectionError("coordination finalize unavailable")
        return await self.delegate.complete(lease, success=success)


@dataclass
class RejectingAutoExtractCoordinator:
    """Return a stable rejection without acquiring a scheduler lease."""

    reason: str = "coordination_rejected"

    async def acquire(
        self,
        *,
        trigger: AutoExtractTrigger,
        tenant_id: str,
        user_id: str,
        conversation_hash: str,
        hash_dedup: bool,
        cooldown_seconds: int,
        lease_seconds: int,
    ) -> CoordinationDecision:
        del (
            trigger,
            tenant_id,
            user_id,
            conversation_hash,
            hash_dedup,
            cooldown_seconds,
            lease_seconds,
        )
        return CoordinationDecision(reason=self.reason)

    async def complete(self, lease: ExtractionLease, *, success: bool) -> bool:
        del lease, success
        raise AssertionError("rejected coordination must not be finalized")


__all__ = [
    "FailingAutoExtractCoordinator",
    "RecordingAutoExtractRuntime",
    "RejectingAutoExtractCoordinator",
]
