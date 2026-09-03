"""Typed, protocol-safe failures for Forge local evidence tools."""

from __future__ import annotations

from contextunity.core.exceptions import register_error

from contextunity.forge.lab.core.exceptions import ContextForgeLabError


@register_error("FORGE_LOCAL_EVIDENCE_ERROR")
class LocalEvidenceError(ContextForgeLabError):
    """Base local-evidence failure with stable MCP adaptation metadata."""

    code = "FORGE_LOCAL_EVIDENCE_ERROR"
    message = "Local evidence operation failed"
    retryable = False
    remedy: str | None = None


@register_error("FORGE_LOCAL_EVIDENCE_INVALID_ARGUMENT")
class LocalEvidenceInvalidArgumentError(LocalEvidenceError):
    """A bounded local-evidence request violated its public contract."""

    code = "FORGE_LOCAL_EVIDENCE_INVALID_ARGUMENT"
    message = "Invalid local evidence request"


@register_error("FORGE_LOCAL_EVIDENCE_STALE")
class LocalEvidenceStaleError(LocalEvidenceError):
    """The disposable Code Map is absent or does not match the live corpus."""

    code = "FORGE_LOCAL_EVIDENCE_STALE"
    message = "Code Map is missing or stale"
    retryable = True
    remedy = "refresh='auto' starts one durable refresh; retry after it completes."


@register_error("FORGE_LOCAL_EVIDENCE_UNAVAILABLE")
class LocalEvidenceUnavailableError(LocalEvidenceError):
    """A required local executable or bounded operation is temporarily unavailable."""

    code = "FORGE_LOCAL_EVIDENCE_UNAVAILABLE"
    message = "Local evidence dependency is unavailable"
    retryable = True
    remedy = "Retry after restoring the reported local dependency."


@register_error("FORGE_LOCAL_EVIDENCE_QUERY_TIMEOUT")
class LocalEvidenceQueryTimeoutError(LocalEvidenceUnavailableError):
    """One bounded local Code Map request exceeded its execution deadline."""

    code = "FORGE_LOCAL_EVIDENCE_QUERY_TIMEOUT"
    message = "Forge could not complete this search within its execution budget"
    remedy = (
        "Repeat the search. Concurrent workspace searches are queued and the next attempt "
        "receives a fresh execution budget."
    )


@register_error("FORGE_LOCAL_EVIDENCE_INVARIANT")
class LocalEvidenceInvariantError(LocalEvidenceError):
    """Derived evidence violated an internal closed schema or path invariant."""

    code = "FORGE_LOCAL_EVIDENCE_INVARIANT"
    message = "Local evidence returned an invalid result"
