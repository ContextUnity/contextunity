"""DevTools — filesystem and subprocess tools for ContextUnity services.

These tools have ZERO Brain dependency. They work immediately
using only the local filesystem and subprocess execution.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

from contextunity.core import get_contextunit_logger
from fastmcp import FastMCP

from contextunity.workshop.config import config

logger = get_contextunit_logger(__name__)

# Known services in the monorepo
KNOWN_SERVICES = [
    "contextunity.brain",
    "contextunity.commerce",
    "contextunity.core",
    "contextunity.router",
    "contextunity.shield",
    "contextunity.spatial",  # extensions/spatial
    "contextunity.view",
    "contextunity.worker",
    "contextunity.workshop",
    "contextunity.zero",
]


def _service_path(service: str) -> Path:
    """Resolve a service name to its directory path."""
    base = config.services_path / service
    if not base.is_dir():
        msg = f"Service '{service}' not found at {base}"
        raise ValueError(msg)
    return base


async def _run_subprocess(
    cmd: list[str],
    cwd: Path,
    timeout: int = 120,
) -> dict[str, Any]:
    """Run a subprocess and capture output."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout_bytes, stderr_bytes = await asyncio.wait_for(
            proc.communicate(),
            timeout=timeout,
        )
        stdout = stdout_bytes.decode("utf-8", errors="replace")
        stderr = stderr_bytes.decode("utf-8", errors="replace")

        # Truncate long output (keep last 300 lines)
        stdout_lines = stdout.splitlines()
        if len(stdout_lines) > 300:
            stdout = f"... ({len(stdout_lines) - 300} lines truncated) ...\n" + "\n".join(
                stdout_lines[-300:]
            )

        return {
            "exit_code": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
        }
    except asyncio.TimeoutError:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": f"Command timed out after {timeout}s",
        }
    except Exception as e:
        return {
            "exit_code": -1,
            "stdout": "",
            "stderr": str(e),
        }


def register(mcp: FastMCP) -> None:
    """Register devtools tools on the MCP server."""

    @mcp.tool(tags={"devtools", "action"})
    async def run_ruff(
        service: str,
        fix: bool = False,
    ) -> dict[str, Any]:
        """Run ruff linter on a ContextUnity service.

        Args:
            service: Service name (e.g. "contextunity.brain")
            fix: Apply auto-fixes (default: False)

        Returns:
            Dict with exit_code, stdout, stderr.
        """
        svc_path = _service_path(service)
        cmd = ["uv", "run", "ruff", "check"]
        if fix:
            cmd.append("--fix")
        cmd.append("src/")

        logger.info("Running ruff on %s (fix=%s)", service, fix)
        result = await _run_subprocess(cmd, cwd=svc_path, timeout=30)

        # Count errors from exit code
        error_count = 0
        if result["exit_code"] != 0:
            for line in result["stdout"].splitlines():
                if line and not line.startswith(("Found", " ", "-")):
                    error_count += 1

        return {
            **result,
            "service": service,
            "error_count": error_count,
        }

    @mcp.tool(tags={"devtools", "action"})
    async def run_tests(
        service: str,
        path: str | None = None,
        timeout: int = 120,
    ) -> dict[str, Any]:
        """Run pytest for a ContextUnity service.

        Args:
            service: Service name (e.g. "contextunity.core")
            path: Specific test file or directory (optional)
            timeout: Max seconds to wait (default: 120)

        Returns:
            Dict with exit_code, stdout, stderr, summary.
        """
        svc_path = _service_path(service)
        cmd = ["uv", "run", "--package", service, "pytest", "-v"]
        if path:
            # Path traversal prevention: reject '..' and absolute paths
            if ".." in path or path.startswith("/"):
                return {
                    "exit_code": -1,
                    "stdout": "",
                    "stderr": f"Invalid path: '{path}' — path traversal not allowed.",
                    "service": service,
                }
            cmd.append(path)

        logger.info("Running tests for %s (path=%s)", service, path)
        result = await _run_subprocess(cmd, cwd=svc_path, timeout=timeout)

        # Parse summary from pytest output
        summary = {}
        for line in result["stdout"].splitlines():
            line_stripped = line.strip()
            has_pass_or_fail = "passed" in line_stripped or "failed" in line_stripped
            if line_stripped.startswith("=") and has_pass_or_fail:
                summary["summary_line"] = line_stripped
                break

        return {
            **result,
            "service": service,
            **summary,
        }

    @mcp.tool(tags={"devtools", "query"})
    async def list_services() -> list[dict[str, Any]]:
        """List all ContextUnity services with basic info.

        Returns:
            List of services with name, has_fulldoc, has_tests, has_mcp, status.
        """
        results = []
        for name in KNOWN_SERVICES:
            svc_dir = config.services_path / name
            if not svc_dir.is_dir():
                continue

            has_fulldoc = (svc_dir / f"{name}-fulldoc.md").exists()
            has_tests = (svc_dir / "tests").is_dir()
            has_pyproject = (svc_dir / "pyproject.toml").exists()

            # Check for MCP
            has_mcp = False
            for mcp_path in [
                svc_dir / "src" / name / "mcp",
                svc_dir / "src" / "mcp",
                svc_dir / "src" / "contextunity" / "mcp",
            ]:
                if mcp_path.is_dir():
                    has_mcp = True
                    break

            results.append(
                {
                    "service": name,
                    "path": str(svc_dir),
                    "has_fulldoc": has_fulldoc,
                    "has_tests": has_tests,
                    "has_mcp": has_mcp,
                    "has_pyproject": has_pyproject,
                }
            )

        return results

    @mcp.tool(tags={"devtools", "query"})
    async def get_service_structure(
        service: str,
        max_depth: int = 3,
    ) -> dict[str, Any]:
        """Get directory tree and key files for a service.

        Args:
            service: Service name (e.g. "contextunity.brain")
            max_depth: Maximum directory depth (default: 3)

        Returns:
            Dict with tree (string), key_files, and stats.
        """
        svc_path = _service_path(service)

        def _build_tree(path: Path, prefix: str = "", depth: int = 0) -> list[str]:
            if depth >= max_depth:
                return [f"{prefix}..."]

            entries = sorted(path.iterdir(), key=lambda p: (not p.is_dir(), p.name))
            # Filter out caches and hidden dirs
            entries = [
                e
                for e in entries
                if e.name
                not in {
                    "__pycache__",
                    ".ruff_cache",
                    ".pytest_cache",
                    ".git",
                    ".venv",
                    "node_modules",
                    ".mypy_cache",
                }
            ]

            lines = []
            for i, entry in enumerate(entries):
                is_last = i == len(entries) - 1
                connector = "└── " if is_last else "├── "
                child_prefix = "    " if is_last else "│   "

                if entry.is_dir():
                    lines.append(f"{prefix}{connector}{entry.name}/")
                    lines.extend(_build_tree(entry, prefix + child_prefix, depth + 1))
                else:
                    size_kb = entry.stat().st_size / 1024
                    lines.append(f"{prefix}{connector}{entry.name} ({size_kb:.1f}K)")
            return lines

        tree_lines = [f"{service}/"] + _build_tree(svc_path)

        # Identify key files
        key_files = {}
        for name, rel_path in [
            ("fulldoc", f"{service}-fulldoc.md"),
            ("pyproject", "pyproject.toml"),
            ("readme", "README.md"),
            ("agents", "AGENTS.md"),
            ("mise", ".mise.toml"),
        ]:
            fp = svc_path / rel_path
            if fp.exists():
                key_files[name] = str(fp)

        return {
            "service": service,
            "tree": "\n".join(tree_lines),
            "key_files": key_files,
        }

    @mcp.tool(tags={"devtools", "query"})
    async def get_service_fulldoc(service: str) -> dict[str, Any]:
        """Read the fulldoc file for a service (raw text, no vector search).

        Args:
            service: Service name (e.g. "contextunity.brain")

        Returns:
            Dict with service, source_path, content, line_count.
        """
        svc_path = _service_path(service)
        fulldoc_path = svc_path / f"{service}-fulldoc.md"

        if not fulldoc_path.exists():
            return {
                "service": service,
                "error": f"No fulldoc found at {fulldoc_path}",
            }

        content = fulldoc_path.read_text(encoding="utf-8")
        return {
            "service": service,
            "source_path": str(fulldoc_path.relative_to(config.monorepo_path)),
            "content": content,
            "line_count": len(content.splitlines()),
        }
