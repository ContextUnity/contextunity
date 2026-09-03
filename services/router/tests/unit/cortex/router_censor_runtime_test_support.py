"""Typed RouterCensor evidence-reader port for runtime contracts."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import pytest
from contextunity.core import ContextToken
from contextunity.core.sdk.responses import SynapseRecord
from contextunity.core.types import JsonDict
from contextunity.core.udb import DebugCase, DebugCaseQuery

from contextunity.router.cortex.router_censor import (
    CensorFaultEvidence,
    ReferenceIntegrity,
    SynapseQEvidence,
)
from contextunity.router.cortex.router_censor_runtime import (
    RouterCensorBrainReader,
    RouterCensorEvidenceReader,
)
from contextunity.router.modules.observability.run_evidence import ExecutionIdentity, FaultRef


@dataclass(frozen=True)
class CensorEvidence:
    faults: tuple[CensorFaultEvidence, ...] = ()
    synapses: tuple[SynapseQEvidence, ...] = ()
    integrity: ReferenceIntegrity = "verified"


@dataclass(frozen=True)
class EvidenceRead:
    tenant_id: str
    current_fault_refs: tuple[FaultRef, ...]
    node_name: str
    node_attempt_id: UUID | None


class RecordingEvidenceReader(RouterCensorEvidenceReader):
    """A typed evidence-reader port that records only public runtime inputs."""

    def __init__(self, evidence: CensorEvidence) -> None:
        self.evidence = evidence
        self.reads: list[EvidenceRead] = []

    async def read(
        self,
        *,
        identity: ExecutionIdentity,
        token: ContextToken,
        current_fault_refs: tuple[FaultRef, ...],
        node_name: str,
        node_attempt_id: UUID | None = None,
    ) -> tuple[
        tuple[CensorFaultEvidence, ...],
        tuple[SynapseQEvidence, ...],
        ReferenceIntegrity,
    ]:
        del token
        self.reads.append(
            EvidenceRead(
                tenant_id=identity.tenant_id,
                current_fault_refs=current_fault_refs,
                node_name=node_name,
                node_attempt_id=node_attempt_id,
            )
        )
        return self.evidence.faults, self.evidence.synapses, self.evidence.integrity


@dataclass(frozen=True)
class SynapseQuery:
    tenant_id: str | None
    action_type: str | None
    min_q: float
    limit: int


class RouterCensorBrainClient:
    """Typed Brain-reader port installed at the public client factory boundary."""

    def __init__(
        self,
        *,
        cases: tuple[DebugCase, ...] = (),
        synapses: tuple[SynapseRecord, ...] = (),
    ) -> None:
        self.cases = cases
        self.synapses = synapses
        self.debug_case_queries: list[DebugCaseQuery] = []
        self.recurring_fault_queries: list[DebugCaseQuery] = []
        self.synapse_queries: list[SynapseQuery] = []

    async def query_debug_cases(self, query: DebugCaseQuery) -> list[DebugCase]:
        self.debug_case_queries.append(query)
        return list(self.cases)

    async def query_recurring_faults(self, query: DebugCaseQuery) -> list[DebugCase]:
        self.recurring_fault_queries.append(query)
        return list(self.cases)

    async def query_synapses(
        self,
        *,
        tenant_id: str | None = None,
        action_type: str | None = None,
        agent_id: str | None = None,
        node_role: str | None = None,
        status: str | None = None,
        scope_path: str | None = None,
        min_q: float = 0.6,
        limit: int = 5,
    ) -> list[SynapseRecord]:
        del agent_id, node_role, status, scope_path
        self.synapse_queries.append(SynapseQuery(tenant_id, action_type, min_q, limit))
        return list(self.synapses)

    async def record_synapse(
        self,
        *,
        tenant_id: str | None = None,
        agent_id: str,
        action_type: str,
        action_data: JsonDict | None = None,
        content_hash: str | None = None,
        graph_name: str | None = None,
        graph_run_id: str | None = None,
        node_id: str | None = None,
        node_name: str | None = None,
        node_role: str = "worker",
        scope_path: str | None = None,
        context_summary: str | None = None,
        client_id: str | None = None,
        fault_class: str | None = None,
        status: str = "active",
        metadata: JsonDict | None = None,
    ) -> JsonDict:
        """Accept the secure-node observation at the same fake Brain boundary."""
        _ = (
            tenant_id,
            agent_id,
            action_type,
            action_data,
            content_hash,
            graph_name,
            graph_run_id,
            node_id,
            node_name,
            node_role,
            scope_path,
            context_summary,
            client_id,
            fault_class,
            status,
            metadata,
        )
        return {"status": "ok"}


_BRAIN_READER_PORT: RouterCensorBrainReader = RouterCensorBrainClient()


def install_router_censor_brain_client(
    monkeypatch: pytest.MonkeyPatch,
    client: RouterCensorBrainClient,
) -> None:
    """Install a typed port without patching individual query methods."""
    from contextunity.router.cortex.compiler.platform_tools.brain import client as client_module

    def get_client(tenant_id: str, token: ContextToken) -> RouterCensorBrainReader:
        del tenant_id, token
        return client

    monkeypatch.setattr(client_module, "get_brain_client", get_client)
