"""ContextForge ASGI application — Starlette with dashboard routes."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import uuid4

from contextunity.core import get_contextunit_logger
from contextunity.core.discovery import register_service
from contextunity.core.grpc_utils import redis_register_host
from contextunity.core.service_health import ServiceHealthTarget, ServiceRuntimeIdentity
from contextunity.core.service_health.config import resolve_service_degradation_config
from contextunity.core.service_health.publisher import ServiceDegradationPublisher
from contextunity.core.service_health.redis import create_redis_degradation_store
from contextunity.core.service_health.runtime import (
    ServiceRuntimeHandle,
    install_service_runtime_handle,
    remove_service_runtime_handle,
)
from grid_view_spec.backends.starlette.static import grid_static_mount
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from contextunity.forge.auth.login import login_routes
from contextunity.forge.auth.middleware import ForgeAuthMiddleware
from contextunity.forge.auth.web_security import ForgeWebSecurityMiddleware
from contextunity.forge.config import get_config, resolve_http_posture
from contextunity.forge.dashboard.host import close_default_sqlite_prefs
from contextunity.forge.dashboard.routes import routes as dashboard_routes

logger = get_contextunit_logger(__name__)


async def healthz(request: Request) -> JSONResponse:
    """Health-check endpoint — always 200 OK."""
    return JSONResponse({"status": "ok"})


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncGenerator[None, None]:
    """Own Forge's exact HTTP runtime registration for this ASGI lifespan."""
    cfg = get_config()
    from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string

    brain_url = cfg.brain_url or "localhost:50051"
    logger.info("ContextForge Brain target: %s", brain_url)
    if not resolve_operator_bearer_string():
        logger.warning(
            "No Forge operator bearer is configured for background Brain clients; "
            "browser dashboard access requires explicit login."
        )
    instance = getattr(cfg, "instance_name", "default") or "default"
    projection = resolve_service_degradation_config(cfg)
    identity = ServiceRuntimeIdentity(
        environment=(
            projection.environment
            if projection is not None
            else ("local" if cfg.local_mode else "default")
        ),
        service="forge",
        instance=instance,
        runtime_id=uuid4(),
        target=ServiceHealthTarget(transport="http", health_path="/healthz"),
    )
    redis_url = cfg.redis.url if cfg.redis.enabled else None
    heartbeat = await register_service(
        service="forge",
        instance=instance,
        endpoint=f"{redis_register_host(cfg.host)}:{cfg.http_port}",
        redis_url=redis_url,
        metadata={"port": cfg.http_port},
        identity=identity,
    )
    publisher = None
    if projection is not None and heartbeat is not None:
        try:
            store = await create_redis_degradation_store(projection)
            publisher = ServiceDegradationPublisher(
                identity=identity,
                store=store,
                max_active_signals=projection.max_active_signals,
            )
            publisher.start(refresh_interval_seconds=projection.refresh_interval_seconds)
        except Exception as exc:
            logger.warning("Forge degradation projection disabled: %s", type(exc).__name__)
    handle = ServiceRuntimeHandle(
        identity=identity,
        health=None,
        heartbeat_task=heartbeat,
        publisher=publisher,
    )
    install_service_runtime_handle(handle)
    try:
        yield
    finally:
        from contextunity.forge.auth.session_store import reset_forge_session_store

        reset_forge_session_store()
        close_default_sqlite_prefs()
        try:
            if publisher is not None:
                try:
                    await publisher.close()
                except Exception as exc:
                    logger.warning(
                        "Forge degradation publisher cleanup failed: %s",
                        type(exc).__name__,
                    )
            if heartbeat is not None:
                _ = heartbeat.cancel()
                try:
                    with suppress(asyncio.CancelledError):
                        await heartbeat
                except Exception as exc:
                    logger.warning(
                        "Forge registry heartbeat cleanup failed: %s",
                        type(exc).__name__,
                    )
        finally:
            _ = remove_service_runtime_handle("forge", runtime_id=identity.runtime_id)


def create_app() -> Starlette:
    """Build the Forge ASGI app under the HTTP posture resolved from ``get_config()``.

    ``uvicorn contextunity.forge.app:app`` imports the module-level ``app`` built here,
    so every launch path runs the same fail-closed posture guard.

    Raises:
        ConfigurationError: ``resolve_http_posture`` refuses the configuration.
    """
    cfg = get_config()
    posture = resolve_http_posture(cfg)
    routes: list[Route | Mount] = [Route("/healthz", healthz)]
    routes.extend(login_routes())
    routes.extend(dashboard_routes)
    try:
        routes.append(grid_static_mount())
    except FileNotFoundError as exc:
        logger.warning("GridViewSpec static assets unavailable: %s", exc)
    static_dir = Path(__file__).parent / "dashboard" / "static"
    if static_dir.is_dir() and any(static_dir.iterdir()):
        routes.append(Mount("/static", StaticFiles(directory=str(static_dir)), name="static"))
    return Starlette(
        routes=routes,
        middleware=[
            Middleware(
                SessionMiddleware,
                secret_key=cfg.session_signing_key,
                https_only=posture.https_only,
                same_site="lax",
            ),
            Middleware(ForgeWebSecurityMiddleware, https_only=posture.https_only),
            Middleware(ForgeAuthMiddleware),
        ],
        lifespan=lifespan,
    )


app = create_app()
