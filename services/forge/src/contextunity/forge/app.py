"""ContextForge ASGI application — Starlette with dashboard routes."""

from __future__ import annotations

import importlib
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from contextunity.core import get_contextunit_logger
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from contextunity.forge.auth.login import login_routes
from contextunity.forge.auth.middleware import ForgeAuthMiddleware
from contextunity.forge.auth.session import get_forge_session, reset_forge_session
from contextunity.forge.config import get_config
from contextunity.forge.dashboard.routes import routes as dashboard_routes

logger = get_contextunit_logger(__name__)


async def healthz(request: Request) -> JSONResponse:
    """Health-check endpoint — always 200 OK."""
    return JSONResponse({"status": "ok"})


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncGenerator[None, None]:
    """Start ForgeSession for production dashboard + Brain admin calls."""
    cfg = get_config()
    reset_forge_session()
    if not cfg.local_mode and cfg.security.project_secret.strip():
        try:
            await get_forge_session(config=cfg).startup()
            logger.info("ForgeSession started for dashboard backend identity")
        except Exception as exc:
            logger.warning("ForgeSession startup skipped: %s", exc)
    yield
    if not cfg.local_mode:
        try:
            await get_forge_session(config=cfg).shutdown()
        except Exception:
            pass
    reset_forge_session()


cfg = get_config()

all_routes: list[Route | Mount] = [
    Route("/healthz", healthz),
]
all_routes.extend(login_routes())
all_routes.extend(dashboard_routes)

_static_dir = Path(__file__).parent / "dashboard" / "static"
if _static_dir.exists():
    all_routes.append(Mount("/static", StaticFiles(directory=str(_static_dir)), name="static"))

_gvs_pkg = importlib.import_module("grid_view_spec")
_gvs_file = getattr(_gvs_pkg, "__file__", None)
if _gvs_file is not None:
    _grid_static = Path(_gvs_file).resolve().parent / "static" / "grid_view_spec"
    if _grid_static.is_dir():
        all_routes.append(
            Mount("/static/grid", StaticFiles(directory=str(_grid_static)), name="grid_static")
        )

middleware_stack = [
    Middleware(SessionMiddleware, secret_key=cfg.session_signing_key),
    Middleware(ForgeAuthMiddleware),
]

app = Starlette(
    routes=all_routes,
    middleware=middleware_stack,
    lifespan=lifespan,
)
