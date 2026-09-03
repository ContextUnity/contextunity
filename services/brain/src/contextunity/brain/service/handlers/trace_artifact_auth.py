"""Fail-closed user binding for protected execution-trace artifacts."""

from __future__ import annotations

from collections.abc import Mapping

import grpc
from contextunity.core.exceptions import SecurityError
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound, ProjectBound
from contextunity.core.types import is_object_dict

from ..helpers import validate_user_access


def validate_trace_artifact_project_binding(
    token: ContextToken | None,
    project_id: str,
    *,
    allow_platform: bool = False,
) -> None:
    """Require the signed project binding, optionally allowing platform tokens."""
    binding = token.project_binding if token is not None else None
    if isinstance(binding, ProjectBound) and binding.project_id == project_id:
        return
    if allow_platform and isinstance(binding, PlatformBound):
        return
    raise SecurityError(msg="Trace artifact project binding denied")


def validate_trace_artifact_lifecycle_permission(token: ContextToken | None) -> None:
    """Require the dedicated lifecycle permission for archive/restore/purge."""
    if token is None or not token.has_permission(Permissions.TRACE_ARTIFACT_LIFECYCLE):
        raise SecurityError(msg="Trace artifact lifecycle permission denied")


def require_trace_artifact_user(
    token: ContextToken | None,
    user_id: str | None,
    context: grpc.ServicerContext,
) -> str:
    """Bind one artifact RPC to a non-empty authenticated ContextToken.user_id."""
    bound = getattr(token, "user_id", None) if token is not None else None
    if not isinstance(bound, str) or not bound.strip():
        raise SecurityError(msg="Trace artifact user binding denied")
    if not isinstance(user_id, str) or not user_id.strip():
        raise SecurityError(msg="Trace artifact user binding denied")
    validate_user_access(token, user_id, context)
    return user_id


def stored_trace_artifact_user_id(row: Mapping[str, object]) -> str | None:
    """Read the persisted identity user from envelope or archive receipt JSON."""
    for key in ("protected_envelope", "archive_receipt"):
        blob = row.get(key)
        if not is_object_dict(blob):
            continue
        identity = blob.get("identity")
        if not is_object_dict(identity):
            continue
        user_id = identity.get("user_id")
        if isinstance(user_id, str) and user_id.strip():
            return user_id
    return None


def bind_stored_trace_artifact_user(
    token: ContextToken | None,
    row: Mapping[str, object],
    context: grpc.ServicerContext,
    *,
    requested_user_id: str,
) -> None:
    """Deny a different signed user and artifacts that lack a bound user."""
    stored = stored_trace_artifact_user_id(row)
    if stored is None:
        raise SecurityError(msg="Trace artifact user binding denied")
    require_trace_artifact_user(token, stored, context)
    if requested_user_id != stored:
        raise SecurityError(msg="Trace artifact user binding denied")


__all__ = [
    "bind_stored_trace_artifact_user",
    "require_trace_artifact_user",
    "stored_trace_artifact_user_id",
    "validate_trace_artifact_lifecycle_permission",
    "validate_trace_artifact_project_binding",
]
