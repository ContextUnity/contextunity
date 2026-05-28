"""Platform tool infrastructure — generic executor factory and config injection.

Each platform tool file contains only business logic + a Pydantic config class.
The executor wrapping (config injection, error handling, PlatformServiceError)
is handled ONCE here via ``make_platform_executor``.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable
from typing import Any, Callable

from contextunity.core.exceptions import PlatformServiceError, SecurityError
from pydantic import BaseModel


def resolve_tenant_from_state(state: dict[str, Any], *, binding: str = "") -> str:
    """Derive tenant_id from ``state['__token__']`` — token is SPOT.

    Platform tools must NEVER trust ``state['tenant_id']`` (or any
    other state-provided identity field): those are client-writable
    and bypass tenant isolation. The only authoritative source is the
    signed ``ContextToken`` placed into ``state['__token__']`` by the
    graph compiler's platform node executor.

    Raises:
        SecurityError: If no token is present or it carries no
            ``allowed_tenants`` — fail-closed, no ``"default"`` fallback.
    """
    token = state.get("__token__")  # secure_node guarantees this is set
    if token is None:
        raise SecurityError(
            message=(
                f"Platform tool{f' {binding!r}' if binding else ''} requires a valid "
                "token. No token in state."
            ),
            tool_binding=binding,
        )
    allowed = tuple(getattr(token, "allowed_tenants", ()) or ())
    if not allowed:
        raise SecurityError(
            message=(
                f"Token has no allowed_tenants; cannot resolve tenant for "
                f"tool{f' {binding!r}' if binding else ''}."
            ),
            tool_binding=binding,
        )
    return allowed[0]


def inject_config_into_state(state: dict[str, Any], config: BaseModel) -> dict[str, Any]:
    """Create a shallow copy of state with config values injected.

    Config fields are placed inside state["__manifest_node_config__"]
    so that existing node functions can resolve them via
    ``get_node_manifest_config()``.

    Defense-in-depth: ``__``-prefixed keys are skipped to prevent
    collision with platform-internal state keys (``__token__``, etc.).
    """
    merged = dict(state)
    config_dict = {
        k: v for k, v in config.model_dump().items() if v is not None and not k.startswith("__")
    }
    if config_dict:
        existing = dict(merged.get("__manifest_node_config__") or {})
        existing.update(config_dict)
        merged["__manifest_node_config__"] = existing
    return merged


def inject_sql_config_into_state(state: dict[str, Any], config: BaseModel) -> dict[str, Any]:
    """Inject Pydantic config fields directly into state for SQL node consumption.

    Unlike RAG tools which use ``__manifest_node_config__``, SQL nodes
    read config from top-level state keys.

    Defense-in-depth: rejects ``__``-prefixed keys to prevent dunder collision.
    """
    from contextunity.core import get_contextunit_logger

    logger = get_contextunit_logger(__name__)
    merged = dict(state)
    for key, value in config.model_dump().items():
        if key.startswith("__"):
            logger.warning("Skipping __-prefixed config key: %s", key)
            continue
        merged[key] = value
    return merged


def make_platform_executor(
    func: Callable[[dict[str, Any]], Any],
    binding: str,
    *,
    inject: str = "rag",
) -> Callable[[dict[str, Any], BaseModel], Awaitable[dict[str, Any]]]:
    """Create a platform tool executor that wraps a tool function.

    This is the SINGLE place where config injection + error wrapping happen.
    Individual tool files contain only logic — no PlatformServiceError,
    no try/except, no registration boilerplate.

    Args:
        func: The tool function to wrap.  Can be sync or async.
              Must accept ``(state: dict) -> dict``.
        binding: Tool binding name (for error messages).
        inject: RouterConfig injection mode — ``"rag"`` uses
                ``__manifest_node_config__``, ``"sql"`` uses top-level
                state keys.
    """
    inject_fn = inject_config_into_state if inject == "rag" else inject_sql_config_into_state
    is_async = asyncio.iscoroutinefunction(func)

    async def _executor(state: dict[str, Any], config: BaseModel) -> dict[str, Any]:
        try:
            merged = inject_fn(state, config)
            result = (await func(merged)) if is_async else func(merged)
            return result if isinstance(result, dict) else {}
        except PlatformServiceError:
            raise
        except Exception as exc:  # wraps-to-domain: re-raises as typed exception
            raise PlatformServiceError(
                message=f"{binding} execution failed",
                tool_binding=binding,
            ) from exc

    _executor.__qualname__ = f"platform_executor[{binding}]"
    return _executor


__all__ = [
    "inject_config_into_state",
    "inject_sql_config_into_state",
    "make_platform_executor",
    "resolve_tenant_from_state",
]
