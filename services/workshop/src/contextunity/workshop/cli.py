"""contextunity.workshop CLI entry point."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

import typer
from contextunity.core import get_context_unit_logger
from rich.console import Console

from contextunity.workshop.compiler.codegen import generate_code
from contextunity.workshop.compiler.parser import parse_blueprint

app = typer.Typer(
    name="contextworkshop",
    help="contextunity.workshop — Pipeline Meta-Compiler and DevOps",
    add_completion=False,
)
console = Console()
logger = get_context_unit_logger(__name__)


def setup_logging(level: str = "INFO"):
    """Setup logging configuration."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


@app.command("compile")
def compile_yaml(
    blueprint: str = typer.Argument(..., help="Path to the YAML blueprint file"),
    output: str = typer.Option("compiled", "--output", "-o", help="Output directory"),
):
    """Compile a YAML blueprint into Python code."""
    setup_logging()
    blueprint_path = Path(blueprint)
    if not blueprint_path.exists():
        logger.error(f"Blueprint file not found: {blueprint_path}")
        sys.exit(1)

    with blueprint_path.open("r", encoding="utf-8") as f:
        yaml_content = f.read()

    try:
        logger.info(f"Parsing blueprint: {blueprint_path}")
        pipeline = parse_blueprint(yaml_content)

        logger.info(f"Generating code for pipeline: {pipeline.metadata.get('name')}")
        files = generate_code(pipeline)

        output_dir = Path(output) / pipeline.metadata.get("name", "pipeline")
        output_dir.mkdir(parents=True, exist_ok=True)

        for filename, content in files.items():
            file_path = output_dir / filename
            with file_path.open("w", encoding="utf-8") as f:
                f.write(content)
            logger.info(f"Created: {file_path}")

        logger.info("Compilation successful 🚀")

    except Exception as e:
        logger.error(f"Compilation failed: {e}")
        sys.exit(1)


@app.command("mcp")
def serve_mcp(
    http: bool = typer.Option(False, "--http", help="Start MCP server in streamable-http mode"),
    sse: bool = typer.Option(False, "--sse", help="Start MCP server in SSE mode"),
):
    """Start MCP server (stdio mode by default)."""
    from contextunity.workshop.mcp.server import create_server

    server = create_server()
    if http:
        logger.info("Starting MCP server in streamable-http mode")
        server.run("http")
    elif sse:
        logger.info("Starting MCP server in SSE mode")
        server.run("sse")
    else:
        # stdio default (silent logs in stdio mode to avoid breaking protocol)
        server.run("stdio")


if __name__ == "__main__":
    app()
