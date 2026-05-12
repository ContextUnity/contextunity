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
from importlib import import_module
from typing import Generator, Iterable, Protocol

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


TraceAttributeValue = str | bool | int | float
TraceAttributes = dict[str, TraceAttributeValue]


class _SpanLike(Protocol):
    def set_attribute(self, key: str, value: TraceAttributeValue) -> None: ...
    def is_recording(self) -> bool: ...
    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None: ...


class _SpanContextManager(Protocol):
    def __enter__(self) -> _SpanLike: ...
    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool | None: ...


class _TracerLike(Protocol):
    def start_as_current_span(self, name: str, *, attributes: TraceAttributes) -> _SpanContextManager: ...


class _TraceApiLike(Protocol):
    def get_tracer(self, instrumenting_module_name: str, instrumenting_library_version: str) -> _TracerLike: ...
    def get_current_span(self) -> _SpanLike: ...


class _FlagLike(Protocol):
    @property
    def validator(self) -> str: ...


class _SeverityLike(Protocol):
    @property
    def name(self) -> str: ...


class _ShieldResultLike(Protocol):
    @property
    def allowed(self) -> bool: ...
    @property
    def severity(self) -> _SeverityLike: ...
    @property
    def flags(self) -> Iterable[_FlagLike]: ...
    @property
    def latency_ms(self) -> float: ...
    @property
    def reason(self) -> str: ...


class _ShieldLike(Protocol):
    def check(self, user_input: str, context: str = "") -> _ShieldResultLike: ...
    def filter_or_raise(self, user_input: str, context: str = "") -> _ShieldResultLike: ...


def _load_trace() -> _TraceApiLike | None:
    try:
        opentelemetry = import_module("opentelemetry")
        trace_obj = getattr(opentelemetry, "trace", None)
        return trace_obj if trace_obj is not None else None
    except ImportError:
        logger.debug("OpenTelemetry SDK not installed — tracing disabled")
        return None


_trace = _load_trace()
_tracer: _TracerLike | None = _trace.get_tracer("contextunity.shield", "0.2.0") if _trace else None


# ── Span Context Manager ─────────────────────────────────────────


@contextmanager
def shield_span(
    name: str,
    *,
    attributes: TraceAttributes | None = None,
) -> Generator[_SpanLike, None, None]:
    """Create a traced span for a Shield operation.

    If OpenTelemetry is not installed, yields a no-op object.

    Args:
        name: Span name (e.g. "firewall.check", "token.verify").
        attributes: Initial span attributes.

    Yields:
        OTEL Span (or NoOpSpan if OTEL not available).
    """
    if _tracer is not None:
        with _tracer.start_as_current_span(
            f"contextunity.shield.{name}",
            attributes=attributes or {},
        ) as span:
            yield span
    else:
        yield _NoOpSpan()


class _NoOpSpan:
    """No-op span when OpenTelemetry is not available."""

    def set_attribute(self, key: str, value: TraceAttributeValue) -> None:
        pass

    def is_recording(self) -> bool:
        return False

    def set_status(self, status: object, description: str = "") -> None:
        pass

    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None:
        pass

    def record_exception(self, exception: Exception) -> None:
        pass


# ── Security Event Recording ─────────────────────────────────────


def record_security_event(
    name: str,
    *,
    attributes: TraceAttributes | None = None,
) -> None:
    """Record a security event as a span event on the current span.

    If there's no active span, this is a no-op.

    Args:
        name: Event name (e.g. "injection_detected", "token_revoked").
        attributes: Event attributes.
    """
    if _trace is None:
        return

    span = _trace.get_current_span()
    if span and span.is_recording():
        span.add_event(
            f"contextunity.shield.{name}",
            attributes=attributes or {},
        )


def set_shield_attributes(
    span: _SpanLike,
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

    def __init__(self, shield: _ShieldLike) -> None:
        self._shield = shield

    def check(self, user_input: str, context: str = "") -> _ShieldResultLike:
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

    def filter_or_raise(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Filter with OTEL instrumentation."""
        with shield_span("firewall.filter") as span:
            result = self._shield.filter_or_raise(user_input, context)
            set_shield_attributes(span, allowed=result.allowed)
            return result


def is_available() -> bool:
    """Check if OpenTelemetry is available."""
    return _trace is not None


__all__ = [
    "shield_span",
    "record_security_event",
    "set_shield_attributes",
    "InstrumentedShield",
    "is_available",
]
