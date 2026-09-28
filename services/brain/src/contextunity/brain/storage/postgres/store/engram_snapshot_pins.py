"""PostgreSQL verification of snapshot-pinned evidence before Engram activation."""

from __future__ import annotations

from contextunity.core.engrams import EngramCommand

from contextunity.brain.core.exceptions import BrainValidationError
from contextunity.brain.engrams.dependency_index import EngramResolvedDependencies
from contextunity.brain.engrams.edge_evidence import EngramVerifiedSubject, postgres_dependencies
from contextunity.brain.engrams.owner_evidence import resolve_postgres_owner_evidence
from contextunity.brain.engrams.provenance import (
    scope_allows_dependencies,
    scope_allows_scope_path,
)

from .helpers import PgConnection


async def resolve_postgres_command_dependencies(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    project_id: str,
    command: EngramCommand,
) -> EngramResolvedDependencies:
    """Re-resolve a command under its target scope and snapshot pins before writing."""
    resolved = await postgres_dependencies(
        conn,
        tenant_id=tenant_id,
        user_id=user_id,
        subject=subject,
        linked_cell_ids=command.linked_cell_ids,
        evidence_refs=command.evidence_refs,
        target_scope=command.target_scope,
    )
    if not scope_allows_dependencies(command.target_scope, resolved.provenance) or any(
        not scope_allows_scope_path(command.target_scope, dependency.scope_path)
        for dependency in resolved.current_dependencies
    ):
        raise BrainValidationError("Engram evidence exceeds the target scope")
    await _assert_expected_snapshot_pins_current(
        conn,
        subject=subject,
        tenant_id=tenant_id,
        user_id=user_id,
        project_id=project_id,
        command=command,
    )
    return resolved


async def _assert_expected_snapshot_pins_current(
    conn: PgConnection,
    *,
    subject: EngramVerifiedSubject,
    tenant_id: str,
    user_id: str | None,
    project_id: str,
    command: EngramCommand,
) -> None:
    """Reject a deferred write if any owner source differs from its Brain snapshot."""
    for pin in command.expected_evidence_pins:
        reference = pin.evidence_ref
        if reference.kind in {"brain_cell", "cell_edge_revision"}:
            current_hash = (
                await postgres_dependencies(
                    conn,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    subject=subject,
                    linked_cell_ids=(),
                    evidence_refs=(reference,),
                    target_scope=command.target_scope,
                )
            ).provenance.source_hash
        else:
            if user_id is None:
                raise BrainValidationError("service-owned Engrams cannot cite user-owned evidence")
            current_hash = (
                await resolve_postgres_owner_evidence(
                    conn,
                    subject=subject,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    project_id=project_id,
                    requested_scope=command.target_scope,
                    reference=reference,
                )
            ).source_hash
        if current_hash != pin.source_hash:
            raise BrainValidationError(
                "Engram evidence no longer matches the expected snapshot pin"
            )


__all__ = ("resolve_postgres_command_dependencies",)
