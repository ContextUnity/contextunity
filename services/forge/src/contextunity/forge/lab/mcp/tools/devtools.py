"""DevTools — filesystem and subprocess tools for ContextUnity services.

These tools have ZERO Brain dependency. They work immediately
using only the local filesystem and subprocess execution.

Security: devtools tools are tagged ``action`` tier and must NOT receive
a Brain token. They run local subprocesses only.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

from contextunity.core import get_contextunit_logger
from fastmcp import FastMCP

from contextunity.forge.config import get_config
from contextunity.forge.lab.mcp.tools.schemas import (
    CommandResult,
    RuffToolResult,
    ServiceFulldocResult,
    ServiceListing,
    ServiceStructureResult,
    TestToolResult,
)

logger = get_contextunit_logger(__name__)

# Known services in the monorepo — corrected monorepo layout (audit S5)
KNOWN_SERVICES: list[str] = [
    "contextunity.brain",
    "contextunity.commerce",
    "contextunity.core",
    "contextunity.forge",
    "contextunity.router",
    "contextunity.shield",
    "contextunity.spatial",
    "contextunity.worker",
]

# Corrected monorepo path map (audit S5):
#   contextunity.brain   → services/brain        (not services/contextunity.brain)
#   contextunity.core    → packages/core          (not services/contextunity.core)
#   contextunity.commerce → extensions/commerce   (not services/contextunity.commerce)
_SERVICE_ROOT_MAP: dict[str, str] = {
    "contextunity.brain": "services/brain",
    "contextunity.commerce": "extensions/commerce",
    "contextunity.core": "packages/core",
    "contextunity.forge": "services/forge",
    "contextunity.router": "services/router",
    "contextunity.shield": "services/shield",
    "contextunity.spatial": "extensions/spatial",
    "contextunity.worker": "services/worker",
}


def _monorepo_path() -> Path:
    """Return the monorepo root from ForgeConfig."""
    return get_config().monorepo_path


def _service_path(service: str) -> Path:
    """Resolve a service name to its directory path using the corrected monorepo map."""
    monorepo = _monorepo_path()
    rel = _SERVICE_ROOT_MAP.get(service)
    if rel is not None:
        candidate = monorepo / rel
        if candidate.is_dir():
            return candidate
    # Fallback: direct lookup (handles unknown/future services)
    base = monorepo / "services" / service
    if base.is_dir():
        return base
    checked = _SERVICE_ROOT_MAP.get(service, f"services/{service}")
    msg = f"Service '{service}' not found — checked {checked}"
    raise ValueError(msg)


async def _run_subprocess(
    cmd: list[str],
    cwd: Path,
    timeout: int = 120,
) -> CommandResult:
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
            "exit_code": proc.returncode or 0,
            "stdout": stdout,
            "stderr": stderr,
        }
    except TimeoutError:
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


async def run_ruff(
    service: str,
    fix: bool = False,
) -> RuffToolResult:
    """Run ruff linter on a ContextUnity service.

    Args:
        service: Service name (e.g. "contextunity.brain")
        fix: Apply auto-fixes (default: False)

    Returns:
        Dict with exit_code, stdout, stderr.

    Note: This tool runs a local subprocess and does NOT use a Brain token.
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


async def run_tests(
    service: str,
    path: str | None = None,
    timeout: int = 120,
) -> TestToolResult:
    """Run pytest for a ContextUnity service.

    Args:
        service: Service name (e.g. "contextunity.core")
        path: Specific test file or directory (optional)
        timeout: Max seconds to wait (default: 120)

    Returns:
        Dict with exit_code, stdout, stderr, summary.

    Note: This tool runs a local subprocess and does NOT use a Brain token.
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
    summary_line: str | None = None
    for line in result["stdout"].splitlines():
        line_stripped = line.strip()
        has_pass_or_fail = "passed" in line_stripped or "failed" in line_stripped
        if line_stripped.startswith("=") and has_pass_or_fail:
            summary_line = line_stripped

    res: TestToolResult = {
        **result,
        "service": service,
    }
    if summary_line is not None:
        res["summary_line"] = summary_line

    return res


async def list_services() -> list[ServiceListing]:
    """List all ContextUnity services with basic info.

    Returns:
        List of services with name, has_fulldoc, has_tests, has_mcp, status.
    """
    monorepo = _monorepo_path()
    results: list[ServiceListing] = []
    for name in KNOWN_SERVICES:
        rel = _SERVICE_ROOT_MAP.get(name, f"services/{name}")
        svc_dir = monorepo / rel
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


async def get_service_structure(
    service: str,
    max_depth: int = 3,
) -> ServiceStructureResult:
    """Get directory tree and key files for a service.

    Args:
        service: Service name (e.g. "contextunity.brain")
        max_depth: Max directory depth (default: 3)

    Returns:
        Dict with tree (str), key_files, and stats.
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
        lines: list[str] = []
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
    key_files: dict[str, str] = {}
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


async def get_service_fulldoc(service: str) -> ServiceFulldocResult:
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
    monorepo = _monorepo_path()
    return {
        "service": service,
        "source_path": str(fulldoc_path.relative_to(monorepo)),
        "content": content,
        "line_count": len(content.splitlines()),
    }


def register(mcp: FastMCP) -> None:
    """Register devtools tools on the MCP server."""
    mcp.tool(name="run_ruff", tags={"devtools", "action"})(run_ruff)
    mcp.tool(name="run_tests", tags={"devtools", "action"})(run_tests)
    mcp.tool(name="list_services", tags={"devtools", "query"})(list_services)
    mcp.tool(name="get_service_structure", tags={"devtools", "query"})(get_service_structure)
    mcp.tool(name="get_service_fulldoc", tags={"devtools", "query"})(get_service_fulldoc)
