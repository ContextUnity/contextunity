"""ContextForge entrypoint — HTTP (uvicorn) or MCP subcommand."""

from __future__ import annotations

import sys

from contextunity.core.config import get_env

from .config import get_config


def _run_http() -> None:
    import uvicorn

    config = get_config()
    # Bind 0.0.0.0 by default to match the retired ContextView dashboard
    # (it ran `manage.py runserver 0.0.0.0:8300`). The dashboard is auth-gated
    # by ForgeAuthMiddleware (ContextToken required). Override via FORGE_HTTP_HOST.
    host = get_env("FORGE_HTTP_HOST") or "0.0.0.0"  # nosec B104 — parity with ContextView
    uvicorn.run(
        "contextunity.forge.app:app",
        host=host,
        port=config.http_port,
        reload=False,
    )


def _run_mcp(argv: list[str]) -> None:
    transport = "stdio"
    if "--http" in argv:
        transport = "http"
    elif "--sse" in argv:
        transport = "sse"

    from contextunity.forge.mcp.server import run

    run(transport)


def main() -> None:
    """Start Forge HTTP server or MCP process."""
    if len(sys.argv) > 1 and sys.argv[1] == "mcp":
        _run_mcp(sys.argv[2:])
        return
    _run_http()


if __name__ == "__main__":
    main()
