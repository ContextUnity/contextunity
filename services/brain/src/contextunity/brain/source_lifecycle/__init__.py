"""Brain-owned validation and use case for canonical source aggregates."""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Literal, Protocol

from contextunity.core.braincell_identity import (
    BrainCellIdentityInput,
    canonical_braincell_content_hash,
)
from contextunity.core.cell_source import (
    BookSourceRef,
    CellSourceCommand,
    CellSourceRecord,
    CellSourceResult,
    DeleteCellSourceCommand,
    DocumentSourceRef,
    KnowledgeSourceRef,
    QaSourceRef,
    VideoSourceRef,
    WebSourceRef,
    cell_source_command_hash,
    cell_source_record_bytes,
)
from contextunity.core.parsing import json_dumps
from contextunity.core.search_cells import CellKind, CellVisibility
from contextunity.core.tenant_policy import canonical_cell_kind_for_tenant
from contextunity.core.types import JsonDict

from contextunity.brain.core.config.main import get_core_config
from contextunity.brain.core.exceptions import BrainValidationError, SourceLifecycleStateError
from contextunity.brain.source_lifecycle._graph_snapshot import record_title as _record_title
from contextunity.brain.storage.contracts import BrainStorageProtocol

record_title = _record_title


@dataclass(frozen=True)
class ResolvedAdapterEvidence:
    """Brain-owned immutable identity of an approved normalization adapter."""

    name: str
    version: str
    digest: str


@dataclass(frozen=True)
class _NormalizationProfileAuthority:
    source_family: str
    ingestion_kind: str | None
    adapter_evidence: ResolvedAdapterEvidence | None = None


_DOCUMENT_ADAPTER_EVIDENCE = ResolvedAdapterEvidence(
    name="document-normalizer",
    version="1.0.0",
    digest="sha256:" + sha256(b"document-normalizer/v1").hexdigest(),
)

_NORMALIZATION_PROFILES: dict[tuple[str, str], _NormalizationProfileAuthority] = {
    ("knowledge", "1.0.0"): _NormalizationProfileAuthority("ingestion", "knowledge"),
    ("book", "1.0.0"): _NormalizationProfileAuthority("ingestion", "book"),
    ("qa", "1.0.0"): _NormalizationProfileAuthority("ingestion", "qa"),
    ("video", "1.0.0"): _NormalizationProfileAuthority("ingestion", "video"),
    ("web", "1.0.0"): _NormalizationProfileAuthority("ingestion", "web"),
    ("documentation-symbols", "1.0.0"): _NormalizationProfileAuthority(
        "documentation",
        None,
        _DOCUMENT_ADAPTER_EVIDENCE,
    ),
}

type PurgeDecision = Literal["allow", "deny", "unknown"]


class SourcePurgePolicy(Protocol):
    """C0 policy seam; an absent or indeterminate decision denies purge."""

    async def decide(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> PurgeDecision: ...


class _UnknownSourcePurgePolicy:
    async def decide(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> PurgeDecision:
        del command, producer_source_type
        return "unknown"


class OperatorGateSourcePurgePolicy:
    """Produce the internal purge decision resolved from the operator C0 gate."""

    def __init__(self, *, enabled: bool) -> None:
        self._enabled = enabled

    async def decide(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> PurgeDecision:
        del command, producer_source_type
        return "allow" if self._enabled else "deny"


def resolve_normalization_evidence(command: CellSourceCommand) -> ResolvedAdapterEvidence | None:
    """Resolve trusted adapter evidence only from Brain's approved profile registry."""
    profile = (
        command.normalization_profile.profile_id,
        command.normalization_profile.profile_version,
    )
    authority = _NORMALIZATION_PROFILES.get(profile)
    if authority is None:
        raise BrainValidationError(message="Unsupported normalization profile")
    actual = (source_family(command.source), ingestion_kind(command.source))
    if actual != (authority.source_family, authority.ingestion_kind):
        raise BrainValidationError(
            message="Normalization profile does not match the source family and ingestion kind"
        )
    return authority.adapter_evidence


def validate_normalization_profile(command: CellSourceCommand) -> None:
    """Accept only a registered normalization profile for the source's typed kind."""
    resolve_normalization_evidence(command)


def source_key(command_source: object) -> str:
    """Project one strict source variant to its stable kind-owned key."""
    if isinstance(command_source, KnowledgeSourceRef):
        return command_source.source_key
    if isinstance(command_source, BookSourceRef):
        return command_source.book_key
    if isinstance(command_source, QaSourceRef):
        return command_source.session_key
    if isinstance(command_source, VideoSourceRef):
        return command_source.video_id
    if isinstance(command_source, WebSourceRef):
        return command_source.crawl_seed_url
    if isinstance(command_source, DocumentSourceRef):
        return command_source.source_path
    raise BrainValidationError(message="Unknown Cell-source variant")


def source_family(command_source: object) -> str:
    return "documentation" if isinstance(command_source, DocumentSourceRef) else "ingestion"


def ingestion_kind(command_source: object) -> str | None:
    if isinstance(
        command_source,
        KnowledgeSourceRef | BookSourceRef | QaSourceRef | VideoSourceRef | WebSourceRef,
    ):
        return command_source.ingestion_kind
    if isinstance(command_source, DocumentSourceRef):
        return None
    raise BrainValidationError(message="Unknown Cell-source variant")


def source_identity_hash(command: CellSourceCommand | DeleteCellSourceCommand) -> str:
    """Hash the complete authorized source identity, excluding display/content data."""
    identity: JsonDict = {
        "tenant_id": command.subject.tenant_id,
        "user_id": command.subject.user_id,
        "scope_path": command.scope_path,
        "source_family": source_family(command.source),
        "ingestion_kind": ingestion_kind(command.source),
        "source_key": source_key(command.source),
    }
    canonical = json_dumps(identity, sort_keys=True, ensure_ascii=False)
    return "sha256:" + sha256(canonical.encode("utf-8")).hexdigest()


def cell_kind_for_command(command: CellSourceCommand) -> CellKind:
    """Use the existing tenant-owned Cell-kind projection for source records."""
    return canonical_cell_kind_for_tenant(command.subject.tenant_id)


def cell_visibility_for_command(command: CellSourceCommand) -> CellVisibility:
    return "tenant" if command.visibility == "tenant" else "private"


def record_metadata(
    *,
    command: CellSourceCommand,
    record: CellSourceRecord,
    source_id: str,
    revision_id: str,
    ordinal: int,
) -> JsonDict:
    """Build clean presentation metadata plus immutable lifecycle provenance."""
    metadata = JsonDict(record.presentation.model_dump(mode="json"))
    metadata.update(
        {
            "source_family": source_family(command.source),
            "ingestion_kind": ingestion_kind(command.source),
            "source_key": source_key(command.source),
            "source_id": source_id,
            "source_revision_id": revision_id,
            "source_record_key": record.record_key,
            "source_record_ordinal": ordinal,
            "normalization_profile_id": command.normalization_profile.profile_id,
            "normalization_profile_version": command.normalization_profile.profile_version,
        }
    )
    return metadata


def record_content_hash(
    *,
    command: CellSourceCommand,
    record: CellSourceRecord,
    producer_source_type: str,
) -> str:
    """Use the canonical BrainCell hash policy for every revision-scoped Cell."""
    return canonical_braincell_content_hash(
        identity=BrainCellIdentityInput(source_type=producer_source_type),
        tenant_id=command.subject.tenant_id,
        user_id=command.subject.user_id,
        cell_kind=cell_kind_for_command(command),
        content=record.search_text,
    )


def validate_source_lifecycle_bounds(
    command: CellSourceCommand,
    *,
    max_records: int,
    max_record_bytes: int,
    max_revision_bytes: int,
) -> None:
    """Reject a command that exceeds the resolved Brain C0 limits."""
    if len(command.records) > max_records:
        raise BrainValidationError(message="Source revision exceeds the configured record limit")
    record_sizes = tuple(cell_source_record_bytes(record) for record in command.records)
    if any(size > max_record_bytes for size in record_sizes):
        raise BrainValidationError(message="Source record exceeds the configured UTF-8 byte budget")
    if sum(record_sizes) > max_revision_bytes:
        raise BrainValidationError(
            message="Source revision exceeds the configured UTF-8 byte budget"
        )


class SourceLifecycleUseCase:
    """Apply source transitions through one Brain storage authority.

    Configuration bounds and the graph-enrichment gate are captured at
    construction. Storage performs the durable compare-and-swap transition.
    """

    def __init__(
        self,
        storage: BrainStorageProtocol,
        *,
        purge_policy: SourcePurgePolicy | None = None,
    ) -> None:
        """Bind storage and the optional policy that authorizes physical purge.

        Args:
            storage: Brain store that owns source receipts and revisions.
            purge_policy: Additional purge decision owner. Without one,
                physical purge is denied even when its config gate is enabled.
        """
        self._storage = storage
        config = get_core_config()
        self._max_records = config.source_lifecycle.max_records
        self._max_record_bytes = config.source_lifecycle.max_record_bytes
        self._max_revision_bytes = config.source_lifecycle.max_revision_bytes
        self._purge_enabled = config.source_lifecycle.purge_enabled
        self._max_dependency_rows = config.source_lifecycle.max_dependency_rows
        self._graph_enrichment_enabled = config.graph_enrichment.enabled
        self._graph_enrichment_retry_limit = config.graph_enrichment.retry_limit
        self._purge_policy = purge_policy or _UnknownSourcePurgePolicy()

    async def ingest(
        self,
        *,
        command: CellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        """Accept or replay one complete normalized source revision.

        The normalization profile is checked first. A matching operation replay
        returns its stored result before size bounds or graph enqueue are
        evaluated. New work checks size bounds, then delegates its atomic
        transition to storage.

        Args:
            command: Complete source revision with subject and operation ID.
            producer_source_type: Source type established by verified producer
                authority, not by document content.

        Returns:
            The stored replay result or the newly accepted source receipt.

        Raises:
            BrainValidationError: If the profile or revision exceeds its
                configured validation bounds.
        """
        validate_normalization_profile(command)
        replay = await self._storage.get_cell_source_replay(
            tenant_id=command.subject.tenant_id,
            user_id=command.subject.user_id,
            operation_id=str(command.operation_id),
            command_hash=cell_source_command_hash(command),
            producer_source_type=producer_source_type,
        )
        if replay is not None:
            return replay
        validate_source_lifecycle_bounds(
            command,
            max_records=self._max_records,
            max_record_bytes=self._max_record_bytes,
            max_revision_bytes=self._max_revision_bytes,
        )
        if not self._graph_enrichment_enabled:
            return await self._storage.apply_cell_source_command(
                command=command,
                producer_source_type=producer_source_type,
            )
        return await self._storage.apply_cell_source_command(
            command=command,
            producer_source_type=producer_source_type,
            graph_enrichment_retry_limit=self._graph_enrichment_retry_limit,
        )

    async def delete(
        self,
        *,
        command: DeleteCellSourceCommand,
        producer_source_type: str,
    ) -> CellSourceResult:
        """Logically delete a source or request policy-gated physical purge.

        Logical deletion delegates to storage. A purge first checks for an
        identical operation replay, then requires both the captured config gate
        and an affirmative purge-policy decision.

        Args:
            command: Delete or purge command with the expected source revision.
            producer_source_type: Source type established by verified producer
                authority.

        Returns:
            The replayed or newly stored source transition receipt.

        Raises:
            SourceLifecycleStateError: If a new purge is disabled or its policy
                does not authorize cleanup.
        """
        if not command.purge:
            return await self._storage.delete_cell_source(
                command=command,
                producer_source_type=producer_source_type,
            )
        replay = await self._storage.get_cell_source_replay(
            tenant_id=command.subject.tenant_id,
            user_id=command.subject.user_id,
            operation_id=str(command.operation_id),
            command_hash=cell_source_command_hash(command),
            producer_source_type=producer_source_type,
        )
        if replay is not None:
            return replay
        if not self._purge_enabled:
            raise SourceLifecycleStateError(
                message="Source purge is disabled by the operator C0 policy"
            )
        decision = await self._purge_policy.decide(
            command=command,
            producer_source_type=producer_source_type,
        )
        if decision != "allow":
            raise SourceLifecycleStateError(message="Source purge policy did not allow cleanup")
        return await self._storage.purge_cell_source(
            command=command,
            producer_source_type=producer_source_type,
            max_dependency_rows=self._max_dependency_rows,
        )


def compose_source_lifecycle_use_case(storage: BrainStorageProtocol) -> SourceLifecycleUseCase:
    """Build the source-lifecycle application with the operator purge gate.

    Args:
        storage: Brain store that owns source revisions and receipts.

    Returns:
        A use case with the configured graph and purge policies captured.
    """
    return SourceLifecycleUseCase(
        storage,
        purge_policy=OperatorGateSourcePurgePolicy(
            enabled=get_core_config().source_lifecycle.purge_enabled
        ),
    )


__all__ = [
    "OperatorGateSourcePurgePolicy",
    "SourceLifecycleUseCase",
    "SourcePurgePolicy",
    "PurgeDecision",
    "ResolvedAdapterEvidence",
    "cell_kind_for_command",
    "cell_visibility_for_command",
    "ingestion_kind",
    "record_content_hash",
    "record_metadata",
    "resolve_normalization_evidence",
    "source_family",
    "source_identity_hash",
    "source_key",
    "validate_source_lifecycle_bounds",
    "validate_normalization_profile",
]
