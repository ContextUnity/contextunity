import asyncio
import click
from cu.router.cli.registry import register_command

@click.command()
def serve():
    """Start the ContextRouter gRPC service."""
    from cu.router.service.server import serve as grpc_serve
    asyncio.run(grpc_serve())

register_command("serve", serve)
