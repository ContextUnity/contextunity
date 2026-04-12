"""OpenTelemetry integration for contextunity.shield.

Instruments Shield operations (firewall checks, token operations,
policy decisions) as OTEL spans with security-specific attributes.

Graceful degradation: if opentelemetry is not installed, all
instrumentation becomes a no-op.

Usage:
    from contextunity.shield.telemetry import shield_span, record_security_event

    with shield_span("firewall.check") as span:
        span.set_attribute("shield.input_length", len(text))
        result = shield.check(text)
        span.set_attribute("shield.allowed", result.allowed)
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Generator

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)

# Try to import OpenTelemetry, gracefully degrade if not available
try:
    from opentelemetry import trace

    _tracer = trace.get_tracer("contextunity.shield", "0.2.0")
    _OTEL_AVAILABLE = True
except ImportError:
    _tracer = None
    _OTEL_AVAILABLE = False
    logger.debug("OpenTelemetry SDK not installed — tracing disabled")


# ── Span Context Manager ─────────────────────────────────────────


@contextmanager
def shield_span(
    name: str,
    *,
    attributes: dict[str, Any] | None = None,
) -> Generator[Any, None, None]:
    """Create a traced span for a Shield operation.

    If OpenTelemetry is not installed, yields a no-op object.

    Args:
        name: Span name (e.g. "firewall.check", "token.verify").
        attributes: Initial span attributes.

    Yields:
        OTEL Span (or NoOpSpan if OTEL not available).
    """
    if _OTEL_AVAILABLE and _tracer:
        with _tracer.start_as_current_span(
            f"contextunity.shield.{name}",
            attributes=attributes or {},
        ) as span:
            yield span
    else:
        yield _NoOpSpan()


class _NoOpSpan:
    """No-op span when OpenTelemetry is not available."""

    def set_attribute(self, key: str, value: Any) -> None:
        pass

    def set_status(self, status: Any, description: str = "") -> None:
        pass

    def add_event(self, name: str, attributes: dict | None = None) -> None:
        pass

    def record_exception(self, exception: Exception) -> None:
        pass


# ── Security Event Recording ─────────────────────────────────────


def record_security_event(
    name: str,
    *,
    attributes: dict[str, Any] | None = None,
) -> None:
    """Record a security event as a span event on the current span.

    If there's no active span, this is a no-op.

    Args:
        name: Event name (e.g. "injection_detected", "token_revoked").
        attributes: Event attributes.
    """
    if not _OTEL_AVAILABLE:
        return

    span = trace.get_current_span()
    if span and span.is_recording():
        span.add_event(
            f"contextunity.shield.{name}",
            attributes=attributes or {},
        )


def set_shield_attributes(
    span: Any,
    *,
    allowed: bool | None = None,
    severity: str = "",
    flags: list[str] | None = None,
    latency_ms: float = 0.0,
) -> None:
    """Set standard Shield attributes on a span.

    Args:
        span: OTEL span (or NoOpSpan).
        allowed: Whether the request was allowed.
        severity: Threat severity.
        flags: List of triggered validator names.
        latency_ms: Processing time.
    """
    if allowed is not None:
        span.set_attribute("shield.allowed", allowed)
    if severity:
        span.set_attribute("shield.severity", severity)
    if flags:
        span.set_attribute("shield.flags", ",".join(flags))
    if latency_ms:
        span.set_attribute("shield.latency_ms", latency_ms)


# ── Instrumented Shield Wrapper ──────────────────────────────────


class InstrumentedShield:
    """Shield wrapper that adds OpenTelemetry tracing.

    Drop-in replacement for Shield with automatic span creation.

    Usage:
        from contextunity.shield.firewall import Shield
        from contextunity.shield.telemetry import InstrumentedShield

        shield = InstrumentedShield(Shield())
        result = shield.check("user input")  # Creates OTEL span
    """

    def __init__(self, shield: Any) -> None:
        self._shield = shield

    def check(self, user_input: str, context: str = "") -> Any:
        """Check with OTEL instrumentation."""
        with shield_span(
            "firewall.check",
            attributes={
                "shield.input_length": len(user_input),
                "shield.has_context": bool(context),
            },
        ) as span:
            result = self._shield.check(user_input, context)

            set_shield_attributes(
                span,
                allowed=result.allowed,
                severity=result.severity.name,
                flags=[f.validator for f in result.flags],
                latency_ms=result.latency_ms,
            )

            if not result.allowed:
                record_security_event(
                    "request_blocked",
                    attributes={
                        "reason": result.reason[:500],
                        "severity": result.severity.name,
                    },
                )

            return result

    def filter_or_raise(self, user_input: str, context: str = "") -> Any:
        """Filter with OTEL instrumentation."""
        with shield_span("firewall.filter") as span:
            result = self._shield.filter_or_raise(user_input, context)
            set_shield_attributes(span, allowed=result.allowed)
            return result


def is_available() -> bool:
    """Check if OpenTelemetry is available."""
    return _OTEL_AVAILABLE


__all__ = [
    "shield_span",
    "record_security_event",
    "set_shield_attributes",
    "InstrumentedShield",
    "is_available",
]
