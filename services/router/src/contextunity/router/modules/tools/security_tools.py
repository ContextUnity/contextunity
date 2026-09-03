"""Dispatcher Shield tools backed by the live Shield gRPC contract.

Only ``shield_scan`` is exposed here. Policy evaluation, compliance reporting,
and security audit export require their own typed platform contracts; Router
must not invent RPC names for those capabilities.
"""

from __future__ import annotations

from collections.abc import Callable
from math import isfinite
from typing import Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, is_object_dict, is_object_list
from typing_extensions import TypedDict

from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools import register_tool
from contextunity.router.modules.tools.schemas import SecurityResult

logger = get_contextunit_logger(__name__)

_grpc_stub: object | None = None
_SHIELD_SEVERITIES = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
_THREAT_FIELDS = frozenset({"validator", "reason", "severity"})
_SCAN_RESPONSE_FIELDS = frozenset(
    {"allowed", "blocked", "threats", "risk_score", "severity", "latency_ms"}
)


class _ShieldScanWire(TypedDict):
    """Fully validated Shield Scan wire response used by the public tool."""

    allowed: bool
    blocked: bool
    threats: list[dict[str, str]]
    risk_score: float
    severity: str
    latency_ms: float


def _get_grpc_stub() -> object | None:
    """Return the configured live Shield stub, if remote Shield is enabled."""
    global _grpc_stub
    if _grpc_stub is not None:
        return _grpc_stub

    from contextunity.router.core import get_core_config

    config = get_core_config()
    if not config.shield_url:
        return None

    from contextunity.core import shield_pb2_grpc
    from contextunity.core.grpc_utils import create_channel_sync

    channel = create_channel_sync(config.shield_url, config=config)
    _grpc_stub = shield_pb2_grpc.ShieldServiceStub(channel)
    logger.info("Connected to contextunity.shield gRPC at %s", config.shield_url)
    return _grpc_stub


def _grpc_call(
    rpc_name: Literal["Scan"],
    payload: ContextUnitPayload,
) -> ContextUnitPayload:
    """Call a supported Shield RPC and return its ContextUnit payload."""
    from contextunity.core import ContextUnit, contextunit_pb2
    from contextunity.core.exceptions import ConfigurationError

    from contextunity.router.service.shield_client import shield_metadata

    stub = _get_grpc_stub()
    if stub is None:
        raise ConfigurationError("CU_SHIELD_GRPC_URL not configured")

    unit = ContextUnit(
        payload=payload,
        provenance=[f"router:security_tool:{rpc_name.lower()}"],
    )
    request = unit.to_protobuf(contextunit_pb2)
    rpc_method_obj: object = getattr(stub, rpc_name, None)
    if not callable(rpc_method_obj):
        raise ConfigurationError(f"Shield RPC '{rpc_name}' is not callable")
    rpc_method: Callable[..., object] = rpc_method_obj
    response_obj: object = rpc_method(request, metadata=shield_metadata())
    if not isinstance(response_obj, contextunit_pb2.ContextUnit):
        raise ConfigurationError(f"Shield RPC '{rpc_name}' returned unexpected type")
    response = ContextUnit.from_protobuf(response_obj)
    return response.payload or {}


def _use_rpc() -> bool:
    """Return whether the configured Shield transport is remote gRPC."""
    return _get_grpc_stub() is not None


def _get_bool(payload: ContextUnitPayload, key: str) -> bool | None:
    value = payload.get(key)
    return value if isinstance(value, bool) else None


def _get_float(payload: ContextUnitPayload, key: str) -> float | None:
    value = payload.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return None
    return float(value)


def _get_str(payload: ContextUnitPayload, key: str) -> str | None:
    value = payload.get(key)
    return value if isinstance(value, str) else None


def _get_list_of_dicts(payload: ContextUnitPayload, key: str) -> list[dict[str, str]] | None:
    raw = payload.get(key)
    if not is_object_list(raw):
        return None
    result: list[dict[str, str]] = []
    for item in raw:
        if not is_object_dict(item) or frozenset(item) != _THREAT_FIELDS:
            return None
        validator = item.get("validator")
        reason = item.get("reason")
        severity = item.get("severity")
        if (
            not isinstance(validator, str)
            or not isinstance(reason, str)
            or not isinstance(severity, str)
            or severity not in _SHIELD_SEVERITIES
        ):
            return None
        result.append({"validator": validator, "reason": reason, "severity": severity})
    return result


def _validated_shield_scan_response(payload: ContextUnitPayload) -> _ShieldScanWire | None:
    """Validate the complete Shield Scan wire shape and decision invariant."""
    if frozenset(payload) != _SCAN_RESPONSE_FIELDS:
        return None
    allowed = _get_bool(payload, "allowed")
    blocked = _get_bool(payload, "blocked")
    threats = _get_list_of_dicts(payload, "threats")
    risk_score = _get_float(payload, "risk_score")
    severity = _get_str(payload, "severity")
    latency_ms = _get_float(payload, "latency_ms")
    if (
        allowed is None
        or blocked is None
        or threats is None
        or risk_score is None
        or severity is None
        or latency_ms is None
        or allowed == blocked
    ):
        return None
    if (
        not isfinite(risk_score)
        or not 0.0 <= risk_score <= 1.0
        or not isfinite(latency_ms)
        or latency_ms < 0.0
        or severity not in _SHIELD_SEVERITIES
    ):
        return None
    return {
        "allowed": allowed,
        "blocked": blocked,
        "threats": threats,
        "risk_score": risk_score,
        "severity": severity,
        "latency_ms": latency_ms,
    }


def _fail_closed_security_result() -> SecurityResult:
    """Return the sanitized result for an invalid or failed remote Shield scan."""
    return {"success": False, "allowed": False, "blocked": True}


@tool
async def shield_scan(
    text: str,
    context: str = "",
    validators: list[str] | None = None,
) -> SecurityResult:
    """Scan text for prompt injection, jailbreak attempts, and PII leaks."""
    try:
        use_rpc = _use_rpc()
    except Exception:
        return _fail_closed_security_result()

    if use_rpc:
        try:
            response = _grpc_call(
                "Scan",
                {
                    "text": text,
                    "context": context,
                    "validators": validators or [],
                },
            )
        except Exception:
            return _fail_closed_security_result()
        wire_response = _validated_shield_scan_response(response)
        if wire_response is None:
            return _fail_closed_security_result()
        return {
            "success": True,
            "allowed": wire_response["allowed"],
            "blocked": wire_response["blocked"],
            "threats": wire_response["threats"],
            "risk_score": wire_response["risk_score"],
            "severity": wire_response["severity"],
            "latency_ms": wire_response["latency_ms"],
        }

    from contextunity.shield import PIIValidator, RAGContextValidator, Shield

    shield = Shield()
    if validators:
        configured_validators: list[object] = getattr(shield, "_validators", [])
        if "pii" in validators:
            configured_validators.append(PIIValidator())
        if "rag_context" in validators:
            configured_validators.append(RAGContextValidator())

    scan_result = shield.check(user_input=text, context=context)
    return {
        "success": True,
        "allowed": scan_result.allowed,
        "blocked": scan_result.blocked,
        "threats": [
            {
                "validator": flag.validator,
                "reason": flag.reason,
                "severity": flag.severity.name,
            }
            for flag in scan_result.flags
        ],
        "risk_score": scan_result.severity.value / 3.0,
        "severity": scan_result.severity.name,
        "latency_ms": scan_result.latency_ms,
    }


_SECURITY_TOOLS = [shield_scan]

for _security_tool in _SECURITY_TOOLS:
    register_tool(_security_tool)


__all__ = ["shield_scan"]
