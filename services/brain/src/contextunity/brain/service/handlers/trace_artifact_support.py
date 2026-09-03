"""Shared protector/profile lookup for execution-trace artifact handlers."""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Mapping

import grpc
from contextunity.core.exceptions import SecurityError
from contextunity.core.parsing import json_dumps
from contextunity.core.tokens import ContextToken

from ...core.exceptions import BrainValidationError
from ..handler_base import BrainHandlerBase
from .trace_artifact_auth import bind_stored_trace_artifact_user


def protected_plaintext(value: object) -> str:
    """Canonical JSON plaintext used by Shield protection of artifact payloads."""
    return b64encode(json_dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")).decode(
        "ascii"
    )


class TraceArtifactSupportMixin(BrainHandlerBase):
    """Resolve the configured Shield protector and C0 lifecycle profile."""

    def _artifact_protector_and_profile(self, profile_id: str):
        settings = self.trace_artifact_settings
        if settings.protector != "shield_rpc" or self.trace_artifact_protector is None:
            raise BrainValidationError("trace artifact protector is unavailable")
        try:
            profile = settings.lifecycle_profile(profile_id)
        except ValueError as exc:
            raise BrainValidationError("trace artifact lifecycle profile is not allowed") from exc
        return self.trace_artifact_protector, profile

    async def _get_user_bound_trace_artifact(
        self,
        token: ContextToken | None,
        context: grpc.ServicerContext,
        *,
        tenant_id: str,
        project_id: str,
        user_id: str,
        artifact_id: str,
    ) -> Mapping[str, object] | None:
        """Read one stored artifact and map user-binding denials to SecurityError."""
        try:
            row = await self.storage.get_execution_trace_artifact(
                tenant_id=tenant_id,
                project_id=project_id,
                user_id=user_id,
                artifact_id=artifact_id,
            )
        except BrainValidationError as exc:
            if "user binding denied" in str(exc):
                raise SecurityError(msg="Trace artifact user binding denied") from exc
            raise
        if row is not None:
            bind_stored_trace_artifact_user(token, row, context, requested_user_id=user_id)
        return row


__all__ = ["TraceArtifactSupportMixin", "protected_plaintext"]
