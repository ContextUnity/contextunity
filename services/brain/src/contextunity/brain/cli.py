"""contextunity.brain CLI entry point."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import override

import typer
from contextunity.core import get_contextunit_logger
from rich.console import Console

app = typer.Typer(
    name="contextbrain",
    help="ContextBrain — Vector Storage, Conversation History, & Knowledge Graph",
    add_completion=False,
    invoke_without_command=True,
)
console = Console()
logger = get_contextunit_logger(__name__)


@app.callback()
def main(ctx: typer.Context):
    """CLI entry point. Backwards-compatible argument routing."""
    if ctx.invoked_subcommand is not None:
        return
    _run_serve()


@app.command("serve")
def serve():
    """Start the gRPC service."""
    _run_serve()


def _run_serve():
    from .service import serve as grpc_serve

    asyncio.run(grpc_serve())


@app.command("publish-ingestion")
def publish_ingestion(
    assets_root: Path = typer.Option(..., exists=True, file_okay=False, resolve_path=True),
    tenant_id: str = typer.Option(...),
    project_id: str = typer.Option(...),
    scope_path: str | None = typer.Option(None),
    bearer_credential: str = typer.Option("brain_ingestion_service_bearer"),
) -> None:
    """Publish complete admitted private-ingestion artifacts through Brain."""
    asyncio.run(
        _run_publish_ingestion(
            assets_root=assets_root,
            tenant_id=tenant_id,
            project_id=project_id,
            scope_path=scope_path,
            bearer_credential=bearer_credential,
        )
    )


async def _run_publish_ingestion(
    *,
    assets_root: Path,
    tenant_id: str,
    project_id: str,
    scope_path: str | None,
    bearer_credential: str,
) -> None:
    from contextunity.core import BrainClient, ContextToken
    from contextunity.core.config import read_credential
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.core.permissions import Permissions
    from contextunity.core.sdk.types import GrpcMetadata
    from contextunity.core.signing import configure_service_signing_backend
    from contextunity.core.token_utils import verify_token_string

    from .core.config import load_config
    from .ingestion.publisher import publish_private_ingestion

    config = load_config()
    bearer = read_credential(bearer_credential)
    if not bearer:
        raise ConfigurationError(f"Missing private-ingestion credential: {bearer_credential}")
    backend = configure_service_signing_backend(
        config.security,
        project_id=project_id,
        local_mode=config.local_mode,
        shield_enabled=bool(config.shield_url),
        shield_url=config.shield_url,
        service_name="brain",
        allowed_tenants=(tenant_id,),
        register_global=False,
    )
    token = verify_token_string(bearer, backend)
    if not isinstance(token, ContextToken):
        raise ConfigurationError("Private-ingestion bearer is invalid or expired")
    if (
        token.user_id is not None
        or token.allowed_tenants != (tenant_id,)
        or token.permissions != (Permissions.BRAIN_WRITE,)
    ):
        raise ConfigurationError("Private-ingestion bearer exceeds or misses its authority")

    class _BearerBrainClient(BrainClient):
        @override
        def _get_metadata(self) -> GrpcMetadata:
            return (("authorization", f"Bearer {bearer}"),)

    brain = _BearerBrainClient(host=config.brain_url, token=token, auth_backend=backend)
    try:
        results = await publish_private_ingestion(
            assets_root=assets_root,
            brain=brain,
            tenant_id=tenant_id,
            scope_path=scope_path,
        )
    finally:
        await brain.close()
    console.print(f"Published {len(results)} private-ingestion source groups")


if __name__ == "__main__":
    app()
