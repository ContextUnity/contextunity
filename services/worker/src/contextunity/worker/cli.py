"""contextunity.worker CLI entry point."""

from __future__ import annotations

import asyncio
import logging
import sys
from typing import Annotated

import typer
from contextunity.core import get_contextunit_logger
from rich.console import Console

app = typer.Typer(
    name="contextworker",
    help="contextunity.worker — The Hands of ContextUnity",
    add_completion=False,
    invoke_without_command=True,
)
console = Console()
logger = get_contextunit_logger(__name__)


def _resolve_cli_tenant(explicit_tenant: str | None) -> str:
    """Resolve an explicit CLI tenant or the sole configured Worker tenant."""
    from contextunity.core.exceptions import SecurityError
    from contextunity.core.tenant_policy import validate_tenant_id

    if explicit_tenant is not None:
        return validate_tenant_id(explicit_tenant, allow_reserved=True)

    from .jobs.memory_synthesis_runtime import default_cli_tenant

    try:
        resolved = default_cli_tenant()
    except SecurityError as exc:
        raise typer.BadParameter(
            "tenant is required when WORKER_TENANTS contains multiple entries; pass --tenant",
            param_hint="--tenant",
        ) from exc
    if resolved is None:
        raise typer.BadParameter(
            "tenant is required when WORKER_TENANTS is empty; pass --tenant or set WORKER_TENANTS",
            param_hint="--tenant",
        )
    return resolved


def setup_logging(level: str = "INFO") -> None:
    """Setup logging configuration."""
    numeric = getattr(logging, level.upper(), None)
    if not isinstance(numeric, int):
        numeric = logging.INFO
    logging.basicConfig(
        level=numeric,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


@app.callback()
def main(
    ctx: typer.Context,
    temporal: Annotated[bool, typer.Option("--temporal", help="Start Temporal worker instead of gRPC service")] = False,
    modules: Annotated[
        list[str] | None, typer.Option("--modules", "-m", help="Temporal modules to run (default: all discovered)")
    ] = None,
    temporal_host: Annotated[
        str | None, typer.Option("--temporal-host", help="Temporal server address (default: TEMPORAL_HOST env)")
    ] = None,
    log_level: Annotated[str, typer.Option("--log-level", help="Log level")] = "INFO",
) -> None:
    """CLI entry point. Backwards-compatible argument routing."""
    if ctx.invoked_subcommand is not None:
        return

    if temporal:
        _run_temporal(modules, temporal_host, log_level)
    else:
        _run_serve()


@app.command("serve")
def serve() -> None:
    """Start the gRPC service."""
    _run_serve()


@app.command("temporal")
def run_temporal(
    modules: Annotated[list[str] | None, typer.Option("--modules", "-m", help="Temporal modules to run")] = None,
    temporal_host: Annotated[str | None, typer.Option("--temporal-host", help="Temporal server address")] = None,
    log_level: Annotated[str, typer.Option("--log-level", help="Log level")] = "INFO",
) -> None:
    """Start Temporal worker mode."""
    _run_temporal(modules, temporal_host, log_level)


@app.command("memory-synthesis")
def memory_synthesis(
    tenant: Annotated[
        str | None,
        typer.Option("--tenant", help="Tenant ID (required unless WORKER_TENANTS has exactly one entry)"),
    ] = None,
    older_than_days: Annotated[int, typer.Option("--older-than-days", min=1, max=3650)] = 30,
    batch_size: Annotated[int, typer.Option("--batch-size", min=1, max=1000)] = 100,
    dry_run: Annotated[bool, typer.Option("--dry-run", help="Report only, no writes")] = False,
) -> None:
    """Run one on-demand Memory Synthesis batch."""
    from .jobs.memory_synthesis import MemorySynthesisRequest, run_memory_synthesis, run_to_wire

    resolved_tenant = _resolve_cli_tenant(tenant)

    result = asyncio.run(
        run_memory_synthesis(
            MemorySynthesisRequest(
                tenant_id=resolved_tenant,
                trigger_mode="admin",
                older_than_days=older_than_days,
                batch_size=batch_size,
                dry_run=dry_run,
            )
        )
    )
    console.print_json(data=run_to_wire(result))


@app.command("embedding-enrichment")
def embedding_enrichment(
    tenant: Annotated[
        str | None,
        typer.Option("--tenant", help="Tenant ID (required unless WORKER_TENANTS has exactly one entry)"),
    ] = None,
) -> None:
    """Run one on-demand embedding enrichment sweep (PATH L; no Temporal)."""
    from .jobs.embedding_enrichment_runtime import run_embedding_enrichment, workflow_request_for_tenant

    resolved_tenant = _resolve_cli_tenant(tenant)

    request = workflow_request_for_tenant(resolved_tenant)
    result = asyncio.run(run_embedding_enrichment(request))
    console.print_json(data=result.model_dump())


def _run_serve() -> None:
    from .server import serve as grpc_serve

    asyncio.run(grpc_serve())


def _run_temporal(modules: list[str] | None, temporal_host: str | None, log_level: str) -> None:
    setup_logging(log_level)

    from .core.registry import get_registry

    registry = get_registry()
    registry.discover_plugins()

    all_modules = registry.get_all_modules()
    if all_modules:
        logger.info("Registered modules:")
        for module in all_modules:
            status = "✓" if module.enabled else "✗"
            logger.info("  [%s] %s -> %s", status, module.name, module.queue)
    else:
        logger.warning("No modules discovered. Register modules before running.")
        sys.exit(1)

    from .core.worker import run_workers

    try:
        asyncio.run(
            run_workers(
                modules=modules,
                temporal_host=temporal_host,
            )
        )
    except KeyboardInterrupt:
        logger.info("Shutting down...")
        sys.exit(0)


if __name__ == "__main__":
    app()
