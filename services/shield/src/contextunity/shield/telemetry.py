"""OpenTelemetry helpers and an instrumented Shield firewall wrapper.

``shield_span`` and ``record_security_event`` support explicit instrumentation.
``InstrumentedShield`` traces firewall checks. When OpenTelemetry is unavailable,
the helpers yield a no-op span and skip event recording.

Usage:
    from contextunity.shield.telemetry import shield_span, record_security_event

    with shield_span("firewall.check") as span:
        span.set_attribute("shield.input_length", len(text))
        result = shield.check(text)
        span.set_attribute("shield.allowed", result.allowed)
"""

from __future__ import annotations

from collections.abc import Generator, Iterable
from contextlib import contextmanager
from importlib import import_module
from typing import Protocol

from contextunity.core import get_contextunit_logger

logger = get_contextunit_logger(__name__)


TraceAttributeValue = str | bool | int | float
TraceAttributes = dict[str, TraceAttributeValue]


class _SpanLike(Protocol):
    """Span operations used by the Shield telemetry helpers."""

    def set_attribute(self, key: str, value: TraceAttributeValue) -> None:
        """Attach a scalar attribute to the active span.

        Args:
            key: Attribute name.
            value: String, boolean, integer, or float value.
        """
        ...

    def is_recording(self) -> bool:
        """Report whether this span accepts recorded events.

        Returns:
            ``True`` when the span is recording.
        """
        ...

    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None:
        """Record a named event on the span.

        Args:
            name: Event name.
            attributes: Optional scalar event attributes.
        """
        ...


class _SpanContextManager(Protocol):
    """Context manager returned by the tracer when starting a span."""

    def __enter__(self) -> _SpanLike:
        """Activate and return the span.

        Returns:
            Span active inside the context.
        """
        ...

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool | None:
        """Close the span when leaving its context.

        Args:
            exc_type: Exception type, if the body raised.
            exc: Raised exception, if any.
            tb: Exception traceback, if any.

        Returns:
            Whether an exception is suppressed, or ``None`` to propagate it.
        """
        ...


class _TracerLike(Protocol):
    """Tracer operation needed to create Shield spans."""

    def start_as_current_span(self, name: str, *, attributes: TraceAttributes) -> _SpanContextManager:
        """Start a span with the supplied security attributes.

        Args:
            name: Operation name for the span.
            attributes: Safe attributes attached at span creation.

        Returns:
            A context manager that yields the active span.
        """
        ...


class _TraceApiLike(Protocol):
    """OpenTelemetry trace operations used by this module."""

    def get_tracer(self, instrumenting_module_name: str, instrumenting_library_version: str) -> _TracerLike:
        """Get a tracer for Shield's instrumentation scope.

        Args:
            instrumenting_module_name: Module scope name.
            instrumenting_library_version: Scope version.

        Returns:
            Tracer that creates current-span contexts.
        """
        ...

    def get_current_span(self) -> _SpanLike:
        """Return the span active in the current execution context.

        Returns:
            Active span, if one is available from the trace API.
        """
        ...


class _FlagLike(Protocol):
    """Security finding with the validator name used in trace attributes."""

    @property
    def validator(self) -> str:
        """Return the validator that produced the finding.

        Returns:
            Validator name.
        """
        ...


class _SeverityLike(Protocol):
    """Severity value exposed through its name for tracing."""

    @property
    def name(self) -> str:
        """Return the severity label.

        Returns:
            Severity label.
        """
        ...


class _ShieldResultLike(Protocol):
    """Firewall result fields consumed by ``InstrumentedShield``."""

    @property
    def allowed(self) -> bool:
        """Report the firewall allow decision.

        Returns:
            ``True`` when the input is allowed.
        """
        ...

    @property
    def severity(self) -> _SeverityLike:
        """Return the highest severity found during the check.

        Returns:
            Severity value with a traceable name.
        """
        ...

    @property
    def flags(self) -> Iterable[_FlagLike]:
        """Return validator findings.

        Returns:
            Findings whose validator names are recorded on the span.
        """
        ...

    @property
    def latency_ms(self) -> float:
        """Return firewall processing time in milliseconds.

        Returns:
            Elapsed processing time.
        """
        ...

    @property
    def reason(self) -> str:
        """Return the firewall decision reason.

        Returns:
            Reason text, used in a blocked-request event.
        """
        ...


class _ShieldLike(Protocol):
    """Firewall operations wrapped with tracing."""

    def check(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Evaluate input and return a firewall decision.

        Args:
            user_input: Prompt text to scan.
            context: Additional text included in the scan.

        Returns:
            Allow/block decision and findings.
        """
        ...

    def filter_or_raise(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Return an allowed result or raise when the firewall blocks input.

        Args:
            user_input: Prompt text to scan.
            context: Additional text included in the scan.

        Returns:
            Allowed firewall result.
        """
        ...


def _load_trace() -> _TraceApiLike | None:
    """Load OpenTelemetry's trace API when installed.

    Returns:
        Trace API object, or ``None`` if OpenTelemetry cannot be imported.
    """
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
    """Yield a Shield span or a no-op span when tracing is unavailable.

    Args:
        name: Operation suffix appended to ``contextunity.shield``.
        attributes: Optional safe span attributes; omitted values produce an
            empty attribute map.

    Yields:
        The active or no-op span.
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
    """Discard attributes and events when OpenTelemetry is unavailable."""

    def set_attribute(self, key: str, value: TraceAttributeValue) -> None:
        """Accept and discard a span attribute.

        Args:
            key: Attribute name.
            value: Scalar attribute value.
        """
        _ = (key, value)

    def is_recording(self) -> bool:
        """Report that the no-op span records nothing.

        Returns:
            Always ``False``.
        """
        return False

    def set_status(self, status: object, description: str = "") -> None:
        """Accept and discard a span status.

        Args:
            status: Status value.
            description: Optional status description.
        """
        _ = (status, description)

    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None:
        """Accept and discard a span event.

        Args:
            name: Event name.
            attributes: Optional event attributes.
        """
        _ = (name, attributes)

    def record_exception(self, exception: Exception) -> None:
        """Accept and discard an exception event.

        Args:
            exception: Exception supplied by the caller.
        """
        _ = exception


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

    Wraps the firewall's ``check`` and ``filter_or_raise`` operations.

    Example::

        from contextunity.shield.firewall import Shield
        from contextunity.shield.telemetry import InstrumentedShield

        shield = InstrumentedShield(Shield())
        result = shield.check("user input")
    """

    _shield: _ShieldLike

    def __init__(self, shield: _ShieldLike) -> None:
        """Wrap a firewall implementation with tracing.

        Args:
            shield: Firewall implementing ``check`` and ``filter_or_raise``.
        """
        self._shield = shield

    def check(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Trace a firewall check and emit an event when it blocks input.

        Args:
            user_input: Prompt text passed to the firewall.
            context: Additional text included in the firewall scan.

        Returns:
            Firewall decision; the span records the decision, severity,
            validator names, and processing time.
        """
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
        """Trace a firewall filter that raises on blocked input.

        Args:
            user_input: Prompt text passed to the firewall.
            context: Additional text included in the firewall scan.

        Returns:
            Allowed firewall result; the span records its allow decision.

        Raises:
            ShieldBlockedError: If the wrapped ``Shield`` blocks the input.
        """
        with shield_span("firewall.filter") as span:
            result = self._shield.filter_or_raise(user_input, context)
            set_shield_attributes(span, allowed=result.allowed)
            return result


def is_available() -> bool:
    """Report whether the trace API loaded at module import.

    Returns:
        ``True`` when the trace API object was found at module import.
    """
    return _trace is not None


__all__ = [
    "shield_span",
    "record_security_event",
    "set_shield_attributes",
    "InstrumentedShield",
    "is_available",
]
