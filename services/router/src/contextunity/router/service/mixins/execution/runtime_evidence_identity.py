"""Resolve immutable runtime-evidence identity at secured execution ingress."""

from __future__ import annotations

from uuid import UUID, uuid4

from contextunity.core import ContextToken, ProjectBound
from contextunity.core.exceptions import SecurityError

from contextunity.router.modules.observability.run_evidence import (
    CorrelationContext,
    EvidenceHash,
    ExecutionIdentity,
)


def _require_nonempty_authority(value: str, *, field_name: str) -> str:
    """Reject missing authority before constructing evidence contracts."""
    if not value:
        raise SecurityError(f"Execution requires a non-empty {field_name}")
    return value


def _resolve_principal_id(token: ContextToken) -> str:
    """Resolve the principal only from the cryptographically verified token."""
    if token.user_id:
        return token.user_id
    if token.token_id:
        return token.token_id
    raise SecurityError("Execution requires a verified principal identity")


def resolve_runtime_evidence_identity(
    *,
    token: ContextToken,
    tenant_id: str,
    project_id: str,
    graph_id: str,
    trace_id: UUID,
    registration_hash: EvidenceHash | None = None,
) -> tuple[ExecutionIdentity, CorrelationContext]:
    """Resolve one immutable identity and correlation pair for a secured run.

    All authority-bearing inputs must already have been resolved by the secured
    Router execution boundary. Request payloads, metadata, and configuration are
    deliberately absent from this interface.
    """
    resolved_tenant_id = _require_nonempty_authority(
        tenant_id,
        field_name="tenant id",
    )
    resolved_project_id = _require_nonempty_authority(
        project_id,
        field_name="project id",
    )
    resolved_graph_id = _require_nonempty_authority(
        graph_id,
        field_name="graph id",
    )

    binding = token.project_binding
    if not isinstance(binding, ProjectBound) or binding.project_id != resolved_project_id:
        raise SecurityError("Verified token project binding does not match the execution project")

    principal_id = _resolve_principal_id(token)
    run_id = uuid4()
    identity = ExecutionIdentity(
        tenant_id=resolved_tenant_id,
        principal_id=principal_id,
        project_id=resolved_project_id,
        graph_id=resolved_graph_id,
        run_id=run_id,
        trace_id=trace_id,
        registration_hash=registration_hash,
    )
    correlation = CorrelationContext(run_id=run_id, trace_id=trace_id)
    return identity, correlation


__all__ = ["resolve_runtime_evidence_identity"]
