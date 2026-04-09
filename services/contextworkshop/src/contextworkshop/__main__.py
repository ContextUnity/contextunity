"""
ContextWorkshop CLI - Pipeline Factory & Compiler
"""

import argparse
import logging
import sys
from pathlib import Path

from contextcore import get_context_unit_logger

from contextworkshop.compiler.codegen import generate_code
from contextworkshop.compiler.parser import parse_blueprint


def setup_logging(level: str = "INFO"):
    """Setup logging configuration."""
    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main():
    parser = argparse.ArgumentParser(description="ContextWorkshop — Pipeline Meta-Compiler")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Command: compile
    compile_parser = subparsers.add_parser(
        "compile", help="Compile a YAML blueprint into Python code"
    )
    compile_parser.add_argument("blueprint", help="Path to the YAML blueprint file")
    compile_parser.add_argument("--output", "-o", default="compiled", help="Output directory")

    args = parser.parse_args()
    logger = get_context_unit_logger(__name__)
    setup_logging()

    if args.command == "compile":
        blueprint_path = Path(args.blueprint)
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

            output_dir = Path(args.output) / pipeline.metadata.get("name", "pipeline")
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

    else:
        parser.print_help()


if __name__ == "__main__":
    main()
