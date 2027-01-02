"""Classify gRPC exceptions and attach client-facing error metadata."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import grpc

from .exceptions import ContextUnityError, SecurityError
from .logging import get_contextunit_logger
from .types import GrpcRequest, GrpcServicerContext

logger = get_contextunit_logger("contextunity.core.grpc_errors")

#: Maps ContextUnityError codes to gRPC status codes.
#: Kept as a module-level constant; ``grpc`` is imported lazily at first use.
_ERROR_CODE_MAP: dict[str, str] = {
    "UNAUTHENTICATED": "UNAUTHENTICATED",
    "PERMISSION_DENIED": "PERMISSION_DENIED",
    "RESOURCE_EXHAUSTED": "RESOURCE_EXHAUSTED",
    "DEADLINE_EXCEEDED": "DEADLINE_EXCEEDED",
    "FAILED_PRECONDITION": "FAILED_PRECONDITION",
    "UNAVAILABLE": "UNAVAILABLE",
    "CONFIGURATION_ERROR": "FAILED_PRECONDITION",
    "SHIELD_DECRYPTION_ERROR": "FAILED_PRECONDITION",
    "SHIELD_VALIDATION_ERROR": "INVALID_ARGUMENT",
    "SHIELD_NOT_FOUND": "NOT_FOUND",
    "SHIELD_UNAUTHENTICATED": "UNAUTHENTICATED",
    "SHIELD_UNAVAILABLE": "UNAVAILABLE",
    "SECURITY_ERROR": "PERMISSION_DENIED",
    "TAMPER_DETECTED": "ABORTED",
    "BRAIN_VALIDATION_ERROR": "INVALID_ARGUMENT",
    "BRAIN_SYNAPSES_DISABLED": "FAILED_PRECONDITION",
    "BRAIN_UDB_DISABLED": "FAILED_PRECONDITION",
    "BRAIN_CELL_EDGES_UNAVAILABLE": "FAILED_PRECONDITION",
    "BRAIN_STORAGE_UNAVAILABLE": "UNAVAILABLE",
    "BRAIN_CELL_EDGE_INGESTION_CAPABILITY_REJECTED": "PERMISSION_DENIED",
    "BRAIN_SYNAPSE_TENANT_MISMATCH": "PERMISSION_DENIED",
    "BRAIN_CELL_NOT_FOUND": "NOT_FOUND",
    "BRAIN_ENGRAM_OPERATION_NOT_FOUND": "NOT_FOUND",
    "BRAIN_OPERATION_CONFLICT": "ABORTED",
    "BRAIN_STALE_SOURCE_REVISION": "ABORTED",
    "BRAIN_SOURCE_LIFECYCLE_STATE_ERROR": "FAILED_PRECONDITION",
    "WORKER_VALIDATION_ERROR": "INVALID_ARGUMENT",
    "WORKER_SCHEDULE_BUSY": "ABORTED",
    "RETRIEVAL_ERROR": "NOT_FOUND",
    "PROVIDER_ERROR": "UNAVAILABLE",
    "STORAGE_ERROR": "UNAVAILABLE",
    "DB_CONNECTION_ERROR": "UNAVAILABLE",
    "PLATFORM_SERVICE_ERROR": "UNAVAILABLE",
    "ROUTER_TOOL_TIMEOUT": "DEADLINE_EXCEEDED",
    "ROUTER_LLM_ERROR": "INTERNAL",
    "ROUTER_CATALOG_ERROR": "FAILED_PRECONDITION",
    "ROUTER_GRAPH_BUILDER_ERROR": "INTERNAL",
    "ROUTER_INTENT_DETECTION_ERROR": "INTERNAL",
    "ROUTER_STREAM_ERROR": "INTERNAL",
    "ROUTER_PII_ERROR": "INTERNAL",
    "ROUTER_STORAGE_ERROR": "UNAVAILABLE",
    "INGESTION_ERROR": "INVALID_ARGUMENT",
    "TRANSFORMER_ERROR": "INVALID_ARGUMENT",
}

#: Prefix fallback for service-specific error codes not listed above.
_SERVICE_PREFIX_MAP: dict[str, str] = {
    "ROUTER": "INTERNAL",
    "BRAIN": "INTERNAL",
    "SHIELD": "FAILED_PRECONDITION",
    "COMMERCE": "INTERNAL",
    "WORKSHOP": "INTERNAL",
    "WORKER": "INTERNAL",
}


def _resolve_status_name(code: str) -> str:
    """Resolve a ContextUnityError code to its gRPC status name."""
    exact = _ERROR_CODE_MAP.get(code)
    if exact is not None:
        return exact
    prefix = code.split("_", 1)[0]
    return _SERVICE_PREFIX_MAP.get(prefix, "INTERNAL")


def get_grpc_status_code(error: ContextUnityError) -> grpc.StatusCode:
    """Map a ContextUnityError to its corresponding gRPC StatusCode."""
    return status_code_from_name(_resolve_status_name(error.code))


def status_code_from_name(name: str) -> grpc.StatusCode:
    """Resolve a gRPC status name to its concrete enum member."""
    import grpc

    known: dict[str, grpc.StatusCode] = {
        "UNAUTHENTICATED": grpc.StatusCode.UNAUTHENTICATED,
        "PERMISSION_DENIED": grpc.StatusCode.PERMISSION_DENIED,
        "FAILED_PRECONDITION": grpc.StatusCode.FAILED_PRECONDITION,
        "ABORTED": grpc.StatusCode.ABORTED,
        "NOT_FOUND": grpc.StatusCode.NOT_FOUND,
        "UNAVAILABLE": grpc.StatusCode.UNAVAILABLE,
        "RESOURCE_EXHAUSTED": grpc.StatusCode.RESOURCE_EXHAUSTED,
        "DEADLINE_EXCEEDED": grpc.StatusCode.DEADLINE_EXCEEDED,
        "INVALID_ARGUMENT": grpc.StatusCode.INVALID_ARGUMENT,
        "INTERNAL": grpc.StatusCode.INTERNAL,
    }
    return known.get(name, grpc.StatusCode.INTERNAL)


def classify_exception(exc: Exception) -> tuple[str, str]:
    """Return the gRPC status name and client-safe message for an exception."""
    if isinstance(exc, SecurityError):
        return _resolve_status_name(exc.code), f"[{exc.code}] Security request denied"
    if isinstance(exc, ContextUnityError):
        return _resolve_status_name(exc.code), f"[{exc.code}] {exc.message}"
    if isinstance(exc, ValueError):
        return "INVALID_ARGUMENT", str(exc) or "Validation error"
    if isinstance(exc, PermissionError):
        return "PERMISSION_DENIED", str(exc) or "Permission denied"
    return "INTERNAL", f"Unexpected {type(exc).__name__}: {exc}"


def log_and_set_metadata(
    method_name: str,
    context: GrpcServicerContext,
    exc: Exception,
    error_message: str,
) -> None:
    """Log a failure and attach its typed code to trailing metadata."""
    if isinstance(exc, ContextUnityError):
        logger.error(
            "%s failed: %s",
            method_name,
            error_message,
            extra={"error_code": exc.code, "error_details": exc.details},
        )
        context.set_trailing_metadata((("error-code", exc.code),))
    else:
        logger.exception("%s unexpected error: %s", method_name, exc)


def extract_request_context(args: tuple[object, ...]) -> tuple[GrpcRequest, GrpcServicerContext]:
    """Extract request and context from a standard ``(self, request, context)`` call."""
    if len(args) < 3:
        raise TypeError("gRPC handler must be called as (self, request, context)")
    request = args[1]
    context = args[2]
    if not isinstance(context, GrpcServicerContext):
        raise TypeError("gRPC context must implement GrpcServicerContext")
    return request, context
