"""Retry-resilient bootstrap orchestration loop.
Sequences the four bootstrap phases with infinite retry on transient
failures:
1. Shield session-token acquisition (if Shield enabled)
2. Shield secrets sync (API keys → Shield vault)
3. Router manifest registration (``RegisterManifest`` RPC)
4. Worker schedule registration (full replace sync whenever the worker
   section is enabled, including an empty schedule set)
After all registrations succeed, opens the persistent
``ToolExecutorStream`` for federated BiDi tool execution.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core.logging import get_contextunit_logger

from ..types import ToolHandler, ToolPayload
from .client import do_register, put_prompts_to_shield, put_secrets_to_shield, register_schedules

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from contextunity.core import contextunit_pb2
    from contextunity.core.sdk.clients.router.async_client import RouterClient
    from contextunity.core.sdk.streaming.bidi import AsyncCancellableStream, StreamLoopControl
    from contextunity.core.sdk.types import GrpcMetadata
    from contextunity.core.signing import AuthBackend

logger = get_contextunit_logger(__name__)

_INITIAL_RETRY_DELAY_SECONDS = 15
_MAX_RETRY_DELAY_SECONDS = 300


def _next_retry_delay(delay_seconds: int) -> int:
    """Return the next exponential retry delay, capped at 5 minutes."""
    return min(delay_seconds * 2, _MAX_RETRY_DELAY_SECONDS)


def _is_grpc_deadline_exceeded(e: Exception) -> bool:
    try:
        import grpc

        code_fn = getattr(e, "code", None)
        return isinstance(e, grpc.RpcError) and callable(code_fn) and code_fn() == grpc.StatusCode.DEADLINE_EXCEEDED
    except ImportError:
        return False


def _format_bootstrap_error(e: Exception, operation: str) -> str:
    from contextunity.core.sdk.streaming.bidi import format_grpc_error

    formatted = format_grpc_error(e)
    if _is_grpc_deadline_exceeded(e):
        return (
            f"{formatted}. Timeout while {operation}: the gRPC call reached its client deadline before "
            "the service replied. Check service availability, network/TLS/DNS, and server-side latency."
        )
    return formatted


def _log_retry(message: str, e: Exception, operation: str, delay_seconds: int, *args: object) -> None:
    logger.error(
        "%s: %s. Retrying in %d seconds...",
        message % args if args else message,
        _format_bootstrap_error(e, operation),
        delay_seconds,
    )


def bootstrap_loop(
    router_url: str,
    project_id: str,
    payload: ToolPayload,
    tool_names: list[str],
    tool_handler: ToolHandler | None,
    resolved_secrets: dict[str, str] | None = None,
    shield_enabled: bool = False,
    shield_url: str = "",
    backend: AuthBackend | None = None,
    prompts: dict[str, str] | None = None,
    allowed_tenants: tuple[str, ...] = (),
    delivery_resume_window_seconds: int = 300,
    delivery_max_cache_entries: int = 1024,
    delivery_max_message_bytes: int = 256 * 1024,
) -> None:
    """Main bootstrap loop: [Shield token] → [Shield sync] → register → stream loop.

    Sequences the four bootstrap phases with infinite retry on transient
    failures. After all registrations succeed, it opens the persistent
    BiDi stream for federated tool execution.

    Args:
        router_url: The Router service gRPC URL.
        project_id: The identifier of the project.
        payload: The registration payload containing the manifest bundle.
        tool_names: A list of registered tool names.
        tool_handler: The tool execution handler callback.
        resolved_secrets: The resolved secrets dict to sync to Shield.
        shield_enabled: Whether Shield integration is enabled.
        shield_url: The Shield service gRPC URL.
        backend: The authentication backend.
        prompts: Canonical node prompts to publish to Shield.
        allowed_tenants: Tenant scopes declared by the project manifest.
        delivery_resume_window_seconds: Project idempotency/status retention window.
        delivery_max_cache_entries: Maximum in-memory terminal delivery records.
        delivery_max_message_bytes: Maximum serialized delivery message size.
    """
    import time

    # ── Shield session token acquisition (with retry) ─────────
    if shield_enabled and shield_url and backend is not None:
        from contextunity.core.signing import (
            HmacBackend,
            SessionTokenBackend,
            _request_session_token,
            set_signing_backend,
        )

        if isinstance(backend, HmacBackend):
            hmac_backend = backend
            retry_delay = _INITIAL_RETRY_DELAY_SECONDS
            while True:
                try:
                    from contextunity.core.sdk.identity import get_required_services
                    from contextunity.core.tokens import ContextToken

                    required_services = get_required_services()
                    # Request the manifest's full tenant scope (v1alpha7 Phase E1).
                    # Shield clamps this to the project's admin-provisioned policy
                    # allowed_tenants ∪ {project_id} — it is never adopted verbatim;
                    # single-tenant manifests resolve to (project_id,) already, so
                    # this is a no-op for them.
                    requested_token = ContextToken(token_id="bootstrap-request", allowed_tenants=allowed_tenants)
                    token, kid, expires_at = _request_session_token(
                        project_id,
                        shield_url,
                        hmac_backend,
                        required_services=required_services,
                        requested_token=requested_token,
                    )
                    backend = SessionTokenBackend(
                        project_id=project_id,
                        session_token=token,
                        kid=kid,
                        expires_at=expires_at,
                        shield_url=shield_url,
                    )
                    set_signing_backend(backend)
                    logger.info("Shield session token acquired for project '%s'", project_id)
                    break
                except Exception as e:
                    _log_retry(
                        "Shield unavailable for '%s'",
                        e,
                        "requesting a Shield session token",
                        retry_delay,
                        project_id,
                    )
                    time.sleep(retry_delay)
                    retry_delay = _next_retry_delay(retry_delay)

    # ── Shield secrets sync (with retry) ──────────────────────
    from contextunity.core.sdk.streaming.bidi import run_stream_loop

    if resolved_secrets and shield_enabled:
        if not shield_url:
            logger.critical(
                (
                    "Shield is enabled in manifest but shield_url is not configured. "
                    "Set CU_SHIELD_GRPC_URL in env or config. Aborting bootstrap."
                )
            )
            return

        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while True:
            try:
                synced = put_secrets_to_shield(
                    project_id,
                    resolved_secrets,
                    shield_url,
                    backend,
                    allowed_tenants=allowed_tenants,
                )
                logger.info("Synced %d API key(s) to Shield: %s", len(synced), ", ".join(synced))
                break
            except Exception as e:
                _log_retry(
                    "Shield sync FAILED for project '%s'",
                    e,
                    "syncing secrets to Shield",
                    retry_delay,
                    project_id,
                )
                time.sleep(retry_delay)
                retry_delay = _next_retry_delay(retry_delay)

    # ── Shield prompt publication (integrity authority, with retry) ──
    # In Shield mode the canonical prompts live in Shield; Router fetches them
    # at execution time using the node's effective tenant.
    if prompts and shield_enabled and shield_url:
        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while True:
            try:
                stored = put_prompts_to_shield(
                    project_id,
                    prompts,
                    shield_url,
                    backend,
                    allowed_tenants=allowed_tenants,
                )
                logger.info("Published %d prompt(s) to Shield: %s", len(stored), ", ".join(stored))
                break
            except Exception as e:
                _log_retry(
                    "Shield prompt publish FAILED for project '%s'",
                    e,
                    "publishing prompts to Shield",
                    retry_delay,
                    project_id,
                )
                time.sleep(retry_delay)
                retry_delay = _next_retry_delay(retry_delay)

    logger.info("Registering with Router at %s...", router_url)
    retry_delay = _INITIAL_RETRY_DELAY_SECONDS
    while True:
        try:
            _ = do_register(router_url, project_id, payload, backend)
            break
        except Exception as e:
            _log_retry(
                "Registration failed",
                e,
                "registering manifest with Router",
                retry_delay,
            )
            time.sleep(retry_delay)
            retry_delay = _next_retry_delay(retry_delay)

    from contextunity.core.sdk.identity import get_worker_bindings

    worker_bindings = get_worker_bindings()
    if worker_bindings.enabled:
        schedules = worker_bindings.schedules
        logger.info("Registering %s worker schedules...", len(schedules))
        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while True:
            try:
                registered = register_schedules(project_id, schedules, backend)
                logger.info("Successfully registered %s worker schedules", registered)
                break
            except Exception as e:
                _log_retry(
                    "Failed to register schedules",
                    e,
                    "registering worker schedules with Router",
                    retry_delay,
                )
                time.sleep(retry_delay)
                retry_delay = _next_retry_delay(retry_delay)

    if not tool_names:
        logger.info("No federated tools — skipping stream executor")
        return

    if not tool_handler:
        logger.warning("No tool_handler provided — stream executor has no tool to run.")
        return

    def re_register() -> str:
        """Re-register manifest on stream reconnect.

        Returns:
            str: The Shield URL returned by Router, if any.
        """
        return do_register(router_url, project_id, payload, backend)

    run_stream_loop(
        router_url=router_url,
        project_id=project_id,
        tool_names=tool_names,
        tool_handler=tool_handler,
        register_fn=re_register,
        backend=backend,
        allowed_tenants=allowed_tenants,
        resume_window_seconds=delivery_resume_window_seconds,
        max_cache_entries=delivery_max_cache_entries,
        max_message_bytes=delivery_max_message_bytes,
    )


async def bootstrap_runtime_loop(
    router_client: RouterClient,
    router_url: str,
    project_id: str,
    payload: ToolPayload,
    tool_names: list[str],
    tool_handler: ToolHandler | None,
    resolved_secrets: dict[str, str] | None,
    shield_enabled: bool,
    shield_url: str,
    backend: AuthBackend,
    prompts: dict[str, str] | None,
    allowed_tenants: tuple[str, ...],
    delivery_resume_window_seconds: int,
    delivery_max_cache_entries: int,
    delivery_max_message_bytes: int,
    control: StreamLoopControl,
) -> None:
    """Run bootstrap and executor RPCs over a project's shared async Router client."""
    import asyncio
    import time

    from contextunity.core.sdk.streaming.bidi import (
        create_stream_metadata,
        run_async_stream_loop,
    )
    from contextunity.core.tokens import ContextToken, ProjectBound

    async def wait_retry(delay_seconds: int) -> bool:
        return await asyncio.to_thread(control.wait, delay_seconds)

    if shield_enabled and shield_url:
        from contextunity.core.signing import (
            HmacBackend,
            SessionTokenBackend,
            _request_session_token,
            set_signing_backend,
        )

        if isinstance(backend, HmacBackend):
            retry_delay = _INITIAL_RETRY_DELAY_SECONDS
            hmac_backend = backend
            while not control.is_cancelled:
                try:

                    def acquire_session_backend() -> SessionTokenBackend:
                        from contextunity.core.sdk.identity import get_required_services

                        requested_token = ContextToken(token_id="bootstrap-request", allowed_tenants=allowed_tenants)
                        token, kid, expires_at = _request_session_token(
                            project_id,
                            shield_url,
                            hmac_backend,
                            required_services=get_required_services(),
                            requested_token=requested_token,
                        )
                        session_backend = SessionTokenBackend(
                            project_id=project_id,
                            session_token=token,
                            kid=kid,
                            expires_at=expires_at,
                            shield_url=shield_url,
                        )
                        set_signing_backend(session_backend)
                        return session_backend

                    backend = await asyncio.to_thread(acquire_session_backend)
                    logger.info("Shield session token acquired for project '%s'", project_id)
                    break
                except Exception as exc:
                    _log_retry(
                        "Shield unavailable for '%s'",
                        exc,
                        "requesting a Shield session token",
                        retry_delay,
                        project_id,
                    )
                    if await wait_retry(retry_delay):
                        return
                    retry_delay = _next_retry_delay(retry_delay)

    if resolved_secrets and shield_enabled:
        if not shield_url:
            raise ValueError("Shield is enabled but shield_url is not configured")
        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while not control.is_cancelled:
            try:
                synced = await asyncio.to_thread(
                    put_secrets_to_shield,
                    project_id,
                    resolved_secrets,
                    shield_url,
                    backend,
                    allowed_tenants=allowed_tenants,
                )
                logger.info("Synced %d API key(s) to Shield: %s", len(synced), ", ".join(synced))
                break
            except Exception as exc:
                _log_retry(
                    "Shield sync FAILED for project '%s'", exc, "syncing secrets to Shield", retry_delay, project_id
                )
                if await wait_retry(retry_delay):
                    return
                retry_delay = _next_retry_delay(retry_delay)

    if prompts and shield_enabled and shield_url:
        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while not control.is_cancelled:
            try:
                stored = await asyncio.to_thread(
                    put_prompts_to_shield,
                    project_id,
                    prompts,
                    shield_url,
                    backend,
                    allowed_tenants=allowed_tenants,
                )
                logger.info("Published %d prompt(s) to Shield: %s", len(stored), ", ".join(stored))
                break
            except Exception as exc:
                _log_retry(
                    "Shield prompt publish FAILED for project '%s'",
                    exc,
                    "publishing prompts to Shield",
                    retry_delay,
                    project_id,
                )
                if await wait_retry(retry_delay):
                    return
                retry_delay = _next_retry_delay(retry_delay)

    from contextunity.core.sdk.bootstrap.client import bootstrap_metadata

    def registration_metadata() -> GrpcMetadata:
        from contextunity.core.sdk.identity import get_allowed_tenants

        return bootstrap_metadata(
            project_id=project_id,
            backend=backend,
            token_id_suffix="service",
            permissions=(f"tools:register:{project_id}",),
            allowed_tenants=get_allowed_tenants() or (project_id,),
        )

    async def register_manifest() -> str:
        return await router_client.register_manifest(
            project_id,
            payload,
            metadata=registration_metadata(),
        )

    logger.info("Registering with Router at %s...", router_url)
    retry_delay = _INITIAL_RETRY_DELAY_SECONDS
    while not control.is_cancelled:
        try:
            _ = await register_manifest()
            break
        except Exception as exc:
            _log_retry("Registration failed", exc, "registering manifest with Router", retry_delay)
            if await wait_retry(retry_delay):
                return
            retry_delay = _next_retry_delay(retry_delay)

    from contextunity.core.sdk.identity import get_worker_bindings

    worker_bindings = get_worker_bindings()
    if worker_bindings.enabled:
        schedules = worker_bindings.schedules
        retry_delay = _INITIAL_RETRY_DELAY_SECONDS
        while not control.is_cancelled:
            try:
                registered = await asyncio.to_thread(register_schedules, project_id, schedules, backend)
                logger.info("Successfully registered %s worker schedules", registered)
                break
            except Exception as exc:
                _log_retry(
                    "Failed to register schedules",
                    exc,
                    "registering worker schedules with Router",
                    retry_delay,
                )
                if await wait_retry(retry_delay):
                    return
                retry_delay = _next_retry_delay(retry_delay)

    if control.is_cancelled or not tool_names or tool_handler is None:
        return

    def stream_factory(
        requests: AsyncIterator[contextunit_pb2.ContextUnit],
    ) -> AsyncCancellableStream:
        token = ContextToken(
            token_id=f"{project_id}-executor",
            project_binding=ProjectBound(project_id),
            permissions=("stream:executor", f"stream:executor:{project_id}"),
            allowed_tenants=allowed_tenants or (project_id,),
            exp_unix=time.time() + 3600,
        )
        stream_metadata = create_stream_metadata(token, backend)
        return router_client.tool_executor_stream(requests, metadata=stream_metadata)

    async def reregister() -> str:
        return await register_manifest()

    await run_async_stream_loop(
        stream_factory,
        project_id,
        tool_names,
        tool_handler,
        register_fn=reregister,
        allowed_tenants=allowed_tenants,
        resume_window_seconds=delivery_resume_window_seconds,
        max_cache_entries=delivery_max_cache_entries,
        max_message_bytes=delivery_max_message_bytes,
        control=control,
    )


_bootstrap_loop = bootstrap_loop
