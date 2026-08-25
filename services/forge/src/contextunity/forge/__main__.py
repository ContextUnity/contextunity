"""ContextForge entrypoint — HTTP (uvicorn), MCP, or operational CLI."""

from __future__ import annotations

import os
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
        "jobs",
        "docs",
    }
)
_SUPERVISED_STDIO_SIGNAL = b"contextunity-cli-supervised-stdio-v1\n"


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


def _run_mcp(argv: list[str]) -> None:
    transport = "stdio"
    if "--http" in argv:
        transport = "http"
    elif "--sse" in argv:
        transport = "sse"

    supervised_args = [arg for arg in argv if arg.startswith("--supervised-stdio-fd=")]
    if transport == "stdio" and len(supervised_args) == 1:
        fd: int | None = None
        try:
            fd = int(supervised_args[0].partition("=")[2])
            signal = os.read(fd, len(_SUPERVISED_STDIO_SIGNAL) + 1)
        except (OSError, ValueError) as error:
            raise RuntimeError("Invalid supervised Forge stdio launch capability") from error
        finally:
            if fd is not None:
                os.close(fd)
        if signal != _SUPERVISED_STDIO_SIGNAL:
            raise RuntimeError("Invalid supervised Forge stdio launch capability")
        from contextunity.forge.mcp.server import local_mcp

        local_mcp.run("stdio", show_banner=False)
        return
    if transport == "stdio":
        raise RuntimeError(
            "Standalone Forge stdio is unsupported; use `contextunity local mcp` "
            "for the supervised writer lifecycle"
        )

    from contextunity.forge.mcp.server import run

    run(transport)


def _run_cli() -> None:
    from contextunity.forge.cli.app import app as cli_app

    cli_app(prog_name="contextunity-forge")


def main() -> None:
    """Start Forge HTTP server, MCP process, or operational CLI."""
    if len(sys.argv) > 1:
        sub = sys.argv[1]
        if sub == "mcp":
            _run_mcp(sys.argv[2:])
            return
        if sub in _CLI_SUBCOMMANDS:
            _run_cli()
            return
    _run_http()


if __name__ == "__main__":
    main()
