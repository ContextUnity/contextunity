"""ContextUnity Core CLI.

Unified CLI for administrative, security, and validation tasks.
"""

import sys

import typer
from contextunity.core.cli.admin import cmd_sync_policy

# Import logic from existing command scripts
from contextunity.core.cli.mint import cmd_hmac, cmd_redis, cmd_rotate, cmd_rotate_redis_key, cmd_shield
from contextunity.core.cli.validate import main as validate_main
from rich.console import Console

app = typer.Typer(
    name="contextcore",
    help="ContextUnity Core CLI — The Kernel of ContextUnity",
    add_completion=False,
)

console = Console()


class SimpleArgs:
    pass


@app.command("hmac")
def mint_hmac():
    """Generate a new CU_PROJECT_SECRET for project integration."""
    sys.exit(cmd_hmac(SimpleArgs()))


@app.command("shield")
def mint_shield():
    """Generate a new SHIELD_MASTER_KEY for cu.shield Enterprise."""
    sys.exit(cmd_shield(SimpleArgs()))


@app.command("redis")
def mint_redis():
    """Generate a new REDIS_SECRET_KEY to encrypt project tokens in Redis."""
    sys.exit(cmd_redis(SimpleArgs()))


@app.command("rotate")
def mint_rotate(project_id: str, redis_url: str = ""):
    """Rotate the active key for a project in Redis (admin operation)."""
    args = SimpleArgs()
    args.project_id = project_id
    args.redis_url = redis_url
    sys.exit(cmd_rotate(args))


@app.command("rotate-redis-key")
def mint_rotate_redis_key(redis_url: str = ""):
    """Re-encrypt the Redis DB with a new REDIS_SECRET_KEY."""
    args = SimpleArgs()
    args.redis_url = redis_url
    sys.exit(cmd_rotate_redis_key(args))


@app.command("validate")
def validate_manifest(manifest_path: str):
    """Validate a contextunity.project.yaml File against the core Pydantic schemas."""
    # validate.main takes sys.argv, so we'll just mock it
    sys.argv = ["contextcore validate", manifest_path]
    sys.exit(validate_main())


@app.command("sync-policy")
def sync_policy(manifest_path: str):
    """Sync project policy via gRPC."""
    args = SimpleArgs()
    args.manifest_path = manifest_path
    cmd_sync_policy(args)


if __name__ == "__main__":
    app()
