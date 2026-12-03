"""ContextForge entrypoint — HTTP (uvicorn) or operational CLI."""

from __future__ import annotations

import sys

from contextunity.core.exceptions import ConfigurationError

from .config import get_config, resolve_http_posture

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

    try:
        config = get_config()
        posture = resolve_http_posture(config)
    except ConfigurationError as exc:
        raise SystemExit(f"Forge HTTP startup refused: {exc}") from None
    uvicorn.run(
        "contextunity.forge.app:app",
        host=posture.host,
        port=config.http_port,
        reload=False,
        ssl_certfile=posture.ssl_certfile,
        ssl_keyfile=posture.ssl_keyfile,
    )


def _run_cli() -> None:
    from contextunity.forge.cli.app import app as cli_app

    cli_app(prog_name="contextunity-forge")


def main() -> None:
    """Start the Forge HTTP server or operational CLI.

    Raises:
        SystemExit: Forge configuration is invalid or refuses the HTTP serving posture.
    """
    if len(sys.argv) > 1:
        sub = sys.argv[1]
        if sub in _CLI_SUBCOMMANDS:
            _run_cli()
            return
    _run_http()


if __name__ == "__main__":
    main()
