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
    def set_attribute(self, key: str, value: TraceAttributeValue) -> None:
        """Set and configure the attribute.

        Args:
            key (str): The database or cache lookup key.
            value (TraceAttributeValue): The value to store or update.
        """
        ...

    def is_recording(self) -> bool:
        """Check if the recording condition is satisfied.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        ...

    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None:
        """Add event.

        Args:
            name (str): The name of the entity.
            attributes (TraceAttributes | None): The attributes parameter.
        """
        ...


class _SpanContextManager(Protocol):
    def __enter__(self) -> _SpanLike:
        """enter  .

        Returns:
            _SpanLike: An instance of _SpanLike.
        """
        ...

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool | None:
        """exit  .

        Args:
            exc_type (object): The exc type parameter.
            exc (object): The exc parameter.
            tb (object): The tb parameter.

        Returns:
            bool | None: An instance of bool | None.
        """
        ...


class _TracerLike(Protocol):
    def start_as_current_span(self, name: str, *, attributes: TraceAttributes) -> _SpanContextManager:
        """Start as current span.

        Args:
            name (str): The name of the entity.

        Returns:
            _SpanContextManager: An instance of _SpanContextManager.
        """
        ...


class _TraceApiLike(Protocol):
    def get_tracer(self, instrumenting_module_name: str, instrumenting_library_version: str) -> _TracerLike:
        """Retrieve the requested tracer.

        Args:
            instrumenting_module_name (str): The instrumenting module name parameter.
            instrumenting_library_version (str): The instrumenting library version parameter.

        Returns:
            _TracerLike: An instance of _TracerLike.
        """
        ...

    def get_current_span(self) -> _SpanLike:
        """Retrieve the requested current span.

        Returns:
            _SpanLike: An instance of _SpanLike.
        """
        ...


class _FlagLike(Protocol):
    """Represent and manage Flag Like logic within the system."""

    @property
    def validator(self) -> str:
        """Validator.

        Returns:
            str: The resulting string value.
        """
        ...


class _SeverityLike(Protocol):
    """Represent and manage Severity Like logic within the system."""

    @property
    def name(self) -> str:
        """Name.

        Returns:
            str: The resulting string value.
        """
        ...


class _ShieldResultLike(Protocol):
    """Represent and manage Shield Result Like logic within the system."""

    @property
    def allowed(self) -> bool:
        """Allowed.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        ...

    @property
    def severity(self) -> _SeverityLike:
        """Severity.

        Returns:
            _SeverityLike: An instance of _SeverityLike.
        """
        ...

    @property
    def flags(self) -> Iterable[_FlagLike]:
        """Flags.

        Returns:
            Iterable[_FlagLike]: An instance of Iterable[_FlagLike].
        """
        ...

    @property
    def latency_ms(self) -> float:
        """Latency ms.

        Returns:
            float: An instance of float.
        """
        ...

    @property
    def reason(self) -> str:
        """Reason.

        Returns:
            str: The resulting string value.
        """
        ...


class _ShieldLike(Protocol):
    def check(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Check if the operation condition is satisfied.

        Args:
            user_input (str): The user input parameter.
            context (str): The request context payload.

        Returns:
            _ShieldResultLike: An instance of _ShieldResultLike.
        """
        ...

    def filter_or_raise(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Filter or raise.

        Args:
            user_input (str): The user input parameter.
            context (str): The request context payload.

        Returns:
            _ShieldResultLike: An instance of _ShieldResultLike.
        """
        ...


def _load_trace() -> _TraceApiLike | None:
    """load trace.

    Returns:
        _TraceApiLike | None: An instance of _TraceApiLike | None.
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
    """Create a traced span for a Shield operation.

    Args:
        name (str): The name of the entity.

    Returns:
        Generator[_SpanLike, None, None]: An instance of Generator[_SpanLike, None, None].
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
        """Set and configure the attribute.

        Args:
            key (str): The database or cache lookup key.
            value (TraceAttributeValue): The value to store or update.
        """
        pass

    def is_recording(self) -> bool:
        """Check if the recording condition is satisfied.

        Returns:
            bool: True if the operation was successful, False otherwise.
        """
        return False

    def set_status(self, status: object, description: str = "") -> None:
        """Set and configure the status.

        Args:
            status (object): The status parameter.
            description (str): The description parameter.
        """
        pass

    def add_event(self, name: str, attributes: TraceAttributes | None = None) -> None:
        """Add event.

        Args:
            name (str): The name of the entity.
            attributes (TraceAttributes | None): The attributes parameter.
        """
        pass

    def record_exception(self, exception: Exception) -> None:
        """Record exception.

        Args:
            exception (Exception): The exception parameter.
        """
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
        """Initialize a new instance of InstrumentedShield.

        Args:
            shield (_ShieldLike): The shield parameter.
        """
        self._shield = shield

    def check(self, user_input: str, context: str = "") -> _ShieldResultLike:
        """Check with OTEL instrumentation.

        Args:
            user_input (str): The user input parameter.
            context (str): The request context payload.

        Returns:
            _ShieldResultLike: An instance of _ShieldResultLike.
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
        """Filter with OTEL instrumentation.

        Args:
            user_input (str): The user input parameter.
            context (str): The request context payload.

        Returns:
            _ShieldResultLike: An instance of _ShieldResultLike.
        """
        with shield_span("firewall.filter") as span:
            result = self._shield.filter_or_raise(user_input, context)
            set_shield_attributes(span, allowed=result.allowed)
            return result


def is_available() -> bool:
    """Check if OpenTelemetry is available.

    Returns:
        bool: True if the operation was successful, False otherwise.
    """
    return _trace is not None


__all__ = [
    "shield_span",
    "record_security_event",
    "set_shield_attributes",
    "InstrumentedShield",
    "is_available",
]
