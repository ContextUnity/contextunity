"""contextunity.forge lab CLI entry point."""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Annotated

import typer
from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_str
from rich.console import Console

from contextunity.forge.lab.compiler.codegen import generate_code
from contextunity.forge.lab.compiler.parser import parse_blueprint

app = typer.Typer(
    name="contextunity-forge-lab",
    help="contextunity.forge lab — Pipeline Meta-Compiler and DevOps",
    add_completion=False,
)

console = Console()
logger = get_contextunit_logger(__name__)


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


@app.command("compile")
def compile_yaml(
    blueprint: Annotated[str, typer.Argument(help="Path to the YAML blueprint file")],
    output: Annotated[
        str,
        typer.Option("--output", "-o", help="Output directory"),
    ] = "compiled",
) -> None:
    """Compile a YAML blueprint into Python code."""
    setup_logging()
    blueprint_path = Path(blueprint)
    if not blueprint_path.exists():
        logger.error("Blueprint file not found: %s", blueprint_path)
        sys.exit(1)

    with blueprint_path.open("r", encoding="utf-8") as f:
        yaml_content = f.read()
    try:
        logger.info("Parsing blueprint: %s", blueprint_path)
        pipeline = parse_blueprint(yaml_content)
        pipeline_name = as_str(pipeline.metadata.get("name", "pipeline"))
        logger.info("Generating code for pipeline: %s", pipeline_name)
        files = generate_code(pipeline)

        output_dir = Path(output) / pipeline_name
        output_dir.mkdir(parents=True, exist_ok=True)
        for filename, content in files.items():
            file_path = output_dir / filename
            with file_path.open("w", encoding="utf-8") as f:
                _ = f.write(content)
            logger.info("Created: %s", file_path)

        logger.info("Compilation successful")
    except Exception as e:
        logger.error("Compilation failed: %s", e)
        sys.exit(1)


@app.command("mcp")
def serve_mcp(
    http: Annotated[
        bool,
        typer.Option("--http", help="Start MCP server in streamable-http mode"),
    ] = False,
    sse: Annotated[
        bool,
        typer.Option("--sse", help="Start MCP server in SSE mode"),
    ] = False,
) -> None:
    """Start the unified Forge MCP server (stdio mode by default)."""
    from contextunity.forge.mcp.server import mcp

    if http:
        logger.info("Starting Forge MCP server in streamable-http mode")
        mcp.run("http")
    elif sse:
        logger.info("Starting Forge MCP server in SSE mode")
        mcp.run("sse")
    else:
        mcp.run("stdio")


if __name__ == "__main__":
    app()
