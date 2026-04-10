"""ContextUnity CLI — unified entry point.

Provides `contextunity` command for local development:
  contextunity up        — start all services (Brain, Router, Worker)
  contextunity status    — check running services
  contextunity stop      — stop all services
"""

from __future__ import annotations

import typer
from rich.console import Console

app = typer.Typer(
    name="contextunity",
    help="ContextUnity — unified local development CLI",
    no_args_is_help=True,
)
console = Console()


@app.command()
def version() -> None:
    """Show ContextUnity version."""
    from contextunity.cli import __version__

    console.print(f"ContextUnity CLI v{__version__}")


@app.command()
def up() -> None:
    """Start Brain, Router, and Worker services in-process side-by-side."""
    import asyncio

    # We must start them in a unified event loop.
    # Service functions:
    from contextunity.brain.service.server import serve as brain_serve
    from contextunity.router.service.server import serve as router_serve
    from contextunity.worker.server import serve as worker_serve

    async def _run_all():
        await asyncio.gather(
            brain_serve(),
            router_serve(),
            worker_serve(),
        )

    try:
        console.print("[green]Starting ContextUnity Mesh (Brain -> Router -> Worker)[/green]")
        asyncio.run(_run_all())
    except KeyboardInterrupt:
        console.print("[yellow]Mesh shutdown initiated by user.[/yellow]")


@app.command()
def status() -> None:
    """Check running services."""
    from contextunity.core.discovery import discover_services

    services = discover_services()
    if not services:
        console.print("No services currently registered in Redis.")
        return

    console.print("[bold green]Running Services:[/bold green]")
    for s in services:
        console.print(f"- [bold cyan]{s.service}[/bold cyan] ({s.instance}) at {s.endpoint}")


if __name__ == "__main__":
    app()
