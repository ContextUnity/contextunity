"""Owner seams for Core exception construction and Redis error safety."""

from __future__ import annotations

from contextunity.core.exceptions import (
    ConfigurationError,
    ContextUnityError,
    ErrorRegistry,
    RedisConnectionError,
    SecurityError,
)


def test_core_registry_roundtrip_preserves_default_and_override_contracts() -> None:
    """Registered Core codes construct their declared type and public payload."""
    assert ErrorRegistry.get(ConfigurationError.code) is ConfigurationError

    default = ErrorRegistry.from_code(ConfigurationError.code)

    assert type(default) is ConfigurationError
    assert default.code == ConfigurationError.code
    assert default.message == "An internal error occurred"
    assert default.details == {}

    override = ErrorRegistry.from_code(
        SecurityError.code,
        message="Access denied",
        request_id="request-123",
    )

    assert type(override) is SecurityError
    assert override.code == SecurityError.code
    assert override.message == "Access denied"
    assert override.details == {"request_id": "request-123"}


def test_core_registry_uses_base_error_for_unregistered_code() -> None:
    """Unknown protocol codes retain caller data in the documented fallback."""
    unknown = ErrorRegistry.from_code(
        "UNREGISTERED_CORE_ERROR",
        message="Fallback message",
        correlation_id="correlation-123",
    )

    assert type(unknown) is ContextUnityError
    assert unknown.code == "UNREGISTERED_CORE_ERROR"
    assert unknown.message == "Fallback message"
    assert unknown.details == {"correlation_id": "correlation-123"}


def test_redis_connection_error_is_constructed_by_registered_code_and_redacts_client_fields() -> None:
    """The registered Redis code constructs its safe, client-visible error type."""
    cause = RuntimeError("password=cause-secret token=cause-token redis://user:cause-url@cache.invalid/private")
    error = ErrorRegistry.from_code(
        RedisConnectionError.code,
        cause=cause,
        url="rediss://user:url-secret@cache.invalid:6379/private?token=query-secret",
        message="password=message-secret redis://user:message-url@message.invalid/private?token=message-token",
        request_id="request-123",
        endpoint="redis://user:detail-url@detail.invalid/private?token=detail-token",
    )

    assert type(error) is RedisConnectionError
    assert error.code == RedisConnectionError.code
    assert error.__cause__ is cause
    assert error.details["cause"] == "RuntimeError"
    assert error.details["safe_url"] == "cache.invalid:6379"
    assert error.details["request_id"] == "request-123"
    assert error.details["endpoint"] == "[REDACTED REDIS URL]"
    default = ErrorRegistry.from_code(RedisConnectionError.code)
    assert type(default) is RedisConnectionError
    assert default.message == "Redis connection failed (unavailable)"
    exposed = f"{error.message} {error.details}"
    for secret in (
        "cause-secret",
        "cause-token",
        "cause-url",
        "url-secret",
        "query-secret",
        "message-secret",
        "message-url",
        "message-token",
        "detail-url",
        "detail-token",
        "/private",
        "redis://",
        "password",
        "token",
    ):
        assert secret not in exposed
