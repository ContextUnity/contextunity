"""Bounded prompt evidence owned by the runtime run recorder."""

from __future__ import annotations

from contextunity.core.sdk.agentic_guidance import AgenticGuidanceEvidence

from contextunity.router.modules.observability.contracts import copy_object_dict
from contextunity.router.modules.observability.run_evidence import (
    PromptEvidence,
    TerminalReason,
    TerminalTraceSnapshot,
)
from contextunity.router.modules.observability.run_recorder import InMemoryRunRecorder
from contextunity.router.modules.observability.run_recorder_port import TerminalStatus


def _prompt_identity(callback_kwargs: dict[str, object]) -> tuple[str, str] | None:
    """Read one exact prompt identity pair from callback metadata."""
    for key in ("metadata", "invocation_params"):
        values = copy_object_dict(callback_kwargs.get(key))
        prompt_ref = values.get("prompt_ref")
        prompt_version = values.get("prompt_version")
        if (
            isinstance(prompt_ref, str)
            and prompt_ref
            and isinstance(prompt_version, str)
            and prompt_version
        ):
            return prompt_ref, prompt_version
    return None


class RuntimeRunEvidenceMixin:
    """Own prompt identity collection and immutable terminal evidence closure."""

    _run_recorder: InMemoryRunRecorder
    _system_prompt_evidence: dict[tuple[str, str], PromptEvidence]

    def _initialize_runtime_evidence(self) -> None:
        """Initialize per-run system prompt identity evidence."""
        self._system_prompt_evidence = {}

    def close(
        self,
        *,
        terminal_status: TerminalStatus,
        terminal_reason: TerminalReason,
        duration_ms: int = 0,
        prompt_evidence: tuple[PromptEvidence, ...] = (),
        provenance: tuple[str, ...] = (),
        security_flags: tuple[str, ...] = (),
    ) -> TerminalTraceSnapshot:
        """Finalize the sole backing recorder from the shared finalizer."""
        all_prompt_evidence = tuple(
            dict.fromkeys((*prompt_evidence, *self._system_prompt_evidence.values()))
        )
        return self._run_recorder.close(
            terminal_status=terminal_status,
            terminal_reason=terminal_reason,
            duration_ms=duration_ms,
            prompt_evidence=all_prompt_evidence,
            provenance=provenance,
            security_flags=security_flags,
        )

    def _record_system_prompt_identity(self, callback_kwargs: dict[str, object]) -> None:
        identity = _prompt_identity(callback_kwargs)
        if identity is None:
            return
        prompt_ref, prompt_version = identity
        self._system_prompt_evidence[identity] = PromptEvidence(
            role="system",
            prompt_ref=prompt_ref,
            prompt_version=prompt_version,
            redacted_preview="",
        )

    @staticmethod
    def _callback_guidance_evidence(
        callback_kwargs: dict[str, object],
    ) -> AgenticGuidanceEvidence | None:
        """Accept only a typed guidance result from the model-boundary callback."""
        value = callback_kwargs.get("guidance_evidence")
        return value if isinstance(value, AgenticGuidanceEvidence) else None


__all__ = ["RuntimeRunEvidenceMixin"]
