"""ContextForge entrypoint — HTTP (uvicorn) or operational CLI."""

from __future__ import annotations

import sys

from contextunity.core.config import get_env

from .config import get_config, validate_http_runtime_security

_CLI_SUBCOMMANDS = frozenset(
    {
        "status",
        "traces",
        "debug-case",
        "fault-spool-status",
        "fault-spool-records",
        "memory",
        "conversations",
    }
)


def _run_http() -> None:
    import uvicorn

    config = get_config()
    host = get_env("FORGE_HTTP_HOST") or "127.0.0.1"
    validate_http_runtime_security(host, config)
    uvicorn.run(
        "contextunity.forge.app:app",
        host=host,
        port=config.http_port,
        reload=False,
    )


def _run_cli() -> None:
    from contextunity.forge.cli.app import app as cli_app

    cli_app(prog_name="contextunity-forge")


def main() -> None:
    """Start the Forge HTTP server or operational CLI."""
    if len(sys.argv) > 1:
        sub = sys.argv[1]
        if sub in _CLI_SUBCOMMANDS:
            _run_cli()
            return
    _run_http()


if __name__ == "__main__":
    main()
