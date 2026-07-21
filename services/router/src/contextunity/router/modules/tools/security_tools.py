"""Dispatcher Shield tools backed by the live Shield gRPC contract.

Only ``shield_scan`` is exposed here. Policy evaluation, compliance reporting,
and security audit export require their own typed platform contracts; Router
must not invent RPC names for those capabilities.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.types import ContextUnitPayload, is_object_dict, is_object_list

from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools import register_tool
from contextunity.router.modules.tools.schemas import SecurityResult

logger = get_contextunit_logger(__name__)

_grpc_stub: object | None = None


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


def _get_bool(payload: ContextUnitPayload, key: str, default: bool = False) -> bool:
    value = payload.get(key)
    return value if isinstance(value, bool) else default


def _get_float(payload: ContextUnitPayload, key: str, default: float = 0.0) -> float:
    value = payload.get(key)
    return (
        float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else default
    )


def _get_str(payload: ContextUnitPayload, key: str, default: str = "") -> str:
    value = payload.get(key)
    return str(value) if value is not None else default


def _get_list_of_dicts(payload: ContextUnitPayload, key: str) -> list[dict[str, str]]:
    raw = payload.get(key)
    if not is_object_list(raw):
        return []
    result: list[dict[str, str]] = []
    for item in raw:
        if not is_object_dict(item):
            continue
        result.append({field: str(value) for field, value in item.items()})
    return result


@tool
async def shield_scan(
    text: str,
    context: str = "",
    validators: list[str] | None = None,
) -> SecurityResult:
    """Scan text for prompt injection, jailbreak attempts, and PII leaks."""
    if _use_rpc():
        response = _grpc_call(
            "Scan",
            {
                "text": text,
                "context": context,
                "validators": validators or [],
            },
        )
        return {
            "success": True,
            "allowed": _get_bool(response, "allowed"),
            "blocked": _get_bool(response, "blocked"),
            "threats": _get_list_of_dicts(response, "threats"),
            "risk_score": _get_float(response, "risk_score"),
            "severity": _get_str(response, "severity"),
            "latency_ms": _get_float(response, "latency_ms"),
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
