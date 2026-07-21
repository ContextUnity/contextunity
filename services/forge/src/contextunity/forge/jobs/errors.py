"""Protocol-safe failures for Forge-local durable jobs."""

from __future__ import annotations

from contextunity.core.exceptions import ContextUnityError, register_error


@register_error("FORGE_JOB_INVALID_ARGUMENT")
class ForgeJobInvalidArgumentError(ContextUnityError):
    code = "FORGE_JOB_INVALID_ARGUMENT"
    message = "Invalid Forge job request"
    retryable = False


@register_error("FORGE_JOB_CAPACITY")
class ForgeJobCapacityError(ContextUnityError):
    code = "FORGE_JOB_CAPACITY"
    message = "Forge job queue capacity reached"
    retryable = True
    remedy = "Retry after queued Forge maintenance work completes."


@register_error("FORGE_JOB_CONFLICT")
class ForgeJobConflictError(ContextUnityError):
    code = "FORGE_JOB_CONFLICT"
    message = "Forge job lease or cursor conflict"
    retryable = True


class ForgeJobHandlerError(Exception):
    """Sanitized kind-owned execution failure consumed by the generic runner."""

    def __init__(self, error_code: str, *, retryable: bool) -> None:
        self.error_code = error_code
        self.retryable = retryable
        super().__init__(error_code)


@register_error("FORGE_JOB_STORAGE")
class ForgeJobStorageError(ContextUnityError):
    code = "FORGE_JOB_STORAGE"
    message = "Forge job storage is unavailable or invalid"
    retryable = False


@register_error("FORGE_JOB_NOT_FOUND")
class ForgeJobNotFoundError(ContextUnityError):
    code = "FORGE_JOB_NOT_FOUND"
    message = "Forge job was not found"
    retryable = False


__all__ = [
    "ForgeJobCapacityError",
    "ForgeJobConflictError",
    "ForgeJobInvalidArgumentError",
    "ForgeJobHandlerError",
    "ForgeJobNotFoundError",
    "ForgeJobStorageError",
]
