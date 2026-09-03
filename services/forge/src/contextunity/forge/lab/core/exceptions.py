"""Exception hierarchy for contextunity.forge.lab.

Single-inheritance from ContextForgeLabError. Each exception has:
- ``code``: stable string for ErrorRegistry + gRPC trailing metadata
- ``message``: safe default for client exposure (never leaks internals)
"""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("FORGE_LAB_ERROR")
class ContextForgeLabError(ContextUnityError):
    """Base exception for contextunity.forge.lab.

    Inherits from ContextUnityError so that centralized gRPC error handlers
    in contextunity.core catch lab-specific exceptions automatically.
    """

    code: str = "FORGE_LAB_ERROR"
    message: str = "Forge Lab service error"


@register_error("FORGE_LAB_CONNECTOR_ERROR")
class ForgeLabConnectorError(ContextForgeLabError):
    """Brain connectivity failure from Forge Lab."""

    code: str = "FORGE_LAB_CONNECTOR_ERROR"
    message: str = "Brain service connection failed"
    retryable = True
    remedy = "Retry after the configured Brain service is ready."


@register_error("FORGE_BRAIN_DEPENDENCY_TIMEOUT")
class ForgeBrainDependencyTimeoutError(ContextForgeLabError):
    """One bounded Forge MCP Brain interaction exhausted its dependency budget."""

    code = "FORGE_BRAIN_DEPENDENCY_TIMEOUT"
    message = "Forge could not complete the Brain request within its dependency budget"
    retryable = True
    remedy = "Repeat the search."


@register_error("FORGE_LAB_INVALID_ARGUMENT")
class ForgeLabInvalidArgumentError(ContextForgeLabError):
    """A Forge Lab request violated its closed input contract."""

    code = "FORGE_LAB_INVALID_ARGUMENT"
    message = "Invalid Forge Lab request"
    retryable = False
    remedy: str | None = None


@register_error("FORGE_LAB_CAPACITY")
class ForgeLabCapacityError(ContextForgeLabError):
    """A bounded Forge Lab queue has reached its configured capacity."""

    code = "FORGE_LAB_CAPACITY"
    message = "Forge Lab queue capacity is exhausted"
    retryable = True
    remedy = "Retry after existing documentation jobs reach a terminal state."


@register_error("FORGE_BRAIN_SEARCH_FAILED")
class ForgeBrainSearchError(ContextForgeLabError):
    """Brain documentation search failed without exposing upstream diagnostics."""

    code = "FORGE_BRAIN_SEARCH_FAILED"
    message = "Brain search failed"
    retryable = True
    remedy = "Retry after the configured Brain service is ready."


@register_error("FORGE_BRAIN_QUERY_FAILED")
class ForgeBrainQueryError(ContextForgeLabError):
    """Brain documentation query failed without exposing upstream diagnostics."""

    code = "FORGE_BRAIN_QUERY_FAILED"
    message = "Brain query failed"
    retryable = True
    remedy = "Retry after the configured Brain service is ready."


@register_error("FORGE_BRAIN_DATA_CONTRACT")
class ForgeBrainDataContractError(ContextForgeLabError):
    """Brain reported a non-retryable persisted-cell contract fault."""

    code = "FORGE_BRAIN_DATA_CONTRACT"
    message = "Brain documentation data contract is invalid"
    retryable = False
    remedy = "Run the Brain documentation visibility reconciliation before retrying."


@register_error("FORGE_BRAIN_DATA_INVALID")
class ForgeBrainDataError(ContextForgeLabError):
    """Indexed Brain documentation violates the bounded public projection."""

    code = "FORGE_BRAIN_DATA_INVALID"
    message = "Indexed documentation is invalid"
    retryable = False
    remedy = "Refresh the affected documentation source before retrying."
