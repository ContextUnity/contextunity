"""Verified service-token policy for the Brain-to-Worker consolidation seam."""

from __future__ import annotations

from .permissions import Permissions
from .tokens import ContextToken, ProjectBound

CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID = "brain-worker-consolidation-execute"


def is_consolidation_worker_execute_token(token: ContextToken, *, tenant_id: str) -> bool:
    """Accept only Brain's minimally scoped, verified dispatch service token.

    The Worker calls this only after its normal token verifier has authenticated
    the serialized token.  These exact signed claims prevent a project-bound
    caller with ``worker:execute`` from directly invoking ConsolidationWorkflow.
    """
    return (
        token.token_id == CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID
        and token.provenance == (f"service:{CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID}",)
        and token.permissions == (Permissions.WORKER_EXECUTE,)
        and token.allowed_tenants == (tenant_id,)
        and isinstance(token.project_binding, ProjectBound)
    )


__all__ = (
    "CONSOLIDATION_WORKER_EXECUTE_TOKEN_ID",
    "is_consolidation_worker_execute_token",
)
