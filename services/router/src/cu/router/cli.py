"""cu.router CLI entry point."""

from __future__ import annotations

import asyncio
import warnings

import typer
from cu.core import get_context_unit_logger
from rich.console import Console

# Suppress Pydantic warning
warnings.filterwarnings(
    "ignore",
    message="Core Pydantic V1 functionality isn't compatible with Python 3.14 or greater",
    category=UserWarning,
    module="pydantic",
)

app = typer.Typer(
    name="contextrouter",
    help="ContextRouter — The Mind of ContextUnity",
    add_completion=False,
    invoke_without_command=True,
)
console = Console()
logger = get_context_unit_logger(__name__)


@app.callback()
def main(ctx: typer.Context):
    """CLI entry point."""
    if ctx.invoked_subcommand is not None:
        return
    _run_serve()


@app.command("serve")
def serve():
    """Start the gRPC service."""
    _run_serve()


def _run_serve():
    from .service.server import serve as grpc_serve

    asyncio.run(grpc_serve())


if __name__ == "__main__":
    app()
