"""contextunity.zero CLI entry point."""

from __future__ import annotations

import asyncio

import typer
from rich.console import Console

app = typer.Typer(
    name="contextzero",
    help="ContextZero — Privacy Proxy Server",
    add_completion=False,
    invoke_without_command=True,
)
console = Console()


@app.callback()
def main(ctx: typer.Context):
    """CLI entry point. Backwards-compatible argument routing."""
    if ctx.invoked_subcommand is not None:
        return
    _run_serve(port=None, workers=10)


@app.command("serve")
def serve(
    port: int = typer.Option(None, help="gRPC port (default: from config or 50053)"),
    workers: int = typer.Option(10, help="Max workers (default: 10)"),
):
    """Start the gRPC service."""
    _run_serve(port=port, workers=workers)


def _run_serve(port: int | None, workers: int):
    from dotenv import load_dotenv

    load_dotenv(override=False)

    from contextunity.core import setup_logging
    from contextunity.core.config import get_core_config as get_shared_config

    config = get_shared_config()
    setup_logging(config=config, service_name="contextunity.zero")

    from contextunity.zero.service import serve as grpc_serve

    asyncio.run(grpc_serve(port=port, max_workers=workers))


if __name__ == "__main__":
    app()
