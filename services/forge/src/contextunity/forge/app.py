"""ContextForge ASGI application — Starlette with dashboard routes."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

from contextunity.core import get_contextunit_logger
from grid_view_spec.backends.starlette.static import grid_static_mounts
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.sessions import SessionMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from contextunity.forge.auth.login import login_routes
from contextunity.forge.auth.middleware import ForgeAuthMiddleware
from contextunity.forge.config import get_config
from contextunity.forge.dashboard.routes import routes as dashboard_routes

logger = get_contextunit_logger(__name__)


async def healthz(request: Request) -> JSONResponse:
    """Health-check endpoint — always 200 OK."""
    return JSONResponse({"status": "ok"})


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncGenerator[None, None]:
    """Log Brain target; operator bearer comes from env (CLI local up or standalone)."""
    cfg = get_config()
    from contextunity.forge.auth.operator_bearer import resolve_operator_bearer_string

    brain_url = cfg.brain_url or "localhost:50051"
    logger.info("ContextForge Brain target: %s", brain_url)
    if not resolve_operator_bearer_string():
        logger.warning(
            "No CU_FORGE_BOOTSTRAP_BEARER — dashboard requires login or "
            "`contextunity local auth login` + `contextunity local up`."
        )
    yield


cfg = get_config()

all_routes: list[Route | Mount] = [
    Route("/healthz", healthz),
]
all_routes.extend(login_routes())
all_routes.extend(dashboard_routes)

try:
    all_routes.extend(grid_static_mounts())
except FileNotFoundError as exc:
    logger.warning("GridViewSpec static assets unavailable: %s", exc)

_static_dir = Path(__file__).parent / "dashboard" / "static"
if _static_dir.is_dir() and any(_static_dir.iterdir()):
    all_routes.append(Mount("/static", StaticFiles(directory=str(_static_dir)), name="static"))

middleware_stack = [
    Middleware(SessionMiddleware, secret_key=cfg.session_signing_key),
    Middleware(ForgeAuthMiddleware),
]

app = Starlette(
    routes=all_routes,
    middleware=middleware_stack,
    lifespan=lifespan,
)
