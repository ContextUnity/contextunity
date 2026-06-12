"""
File watcher utility for contextunity CLI.
Provides async file watching with debounce and service-specific callbacks.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Callable
from pathlib import Path

from contextunity.cli.config import get_project_root
from rich.console import Console
from watchfiles.main import Change

console = Console()


# Service -> paths to watch (relative to project root)
SERVICE_PATHS: dict[str, list[str]] = {
    "core": [
        "packages/core/src/contextunity/",
    ],
    "router": [
        "services/router/src/contextunity/router/",
    ],
    "brain": [
        "services/brain/src/contextunity/brain/",
    ],
    "forge": [
        "services/forge/src/contextunity/forge/",
    ],
    "worker": [
        "services/worker/src/contextunity/worker/",
    ],
}


async def _iter_path_changes(
    paths: list[str],
    *,
    debounce_ms: int,
) -> AsyncIterator[set[tuple[Change, str]]]:
    """Yield debounced watchfiles change batches with an explicit async iterator type."""
    from watchfiles import awatch

    async for changes in awatch(*paths, debounce=debounce_ms):
        yield changes


def _get_existing_paths(project_root: Path) -> list[str]:
    """Get list of existing paths to watch."""
    all_paths: list[str] = []

    for _service, rel_paths in SERVICE_PATHS.items():
        for rel_path in rel_paths:
            full_path = project_root / rel_path
            if full_path.exists():
                all_paths.append(str(full_path))
            else:
                console.print(f"  [yellow]⚠ Path does not exist: {full_path}[/yellow]")

    return all_paths


def _changed_under(changed_path: Path, watch_root: Path) -> bool:
    """Return True when changed_path is inside watch_root."""
    try:
        _ = changed_path.relative_to(watch_root)
        return True
    except ValueError:
        return False


async def watch_and_reload(
    on_change: Callable[[str], None],
    debounce_ms: int = 500,
    project_root: Path | None = None,
) -> None:
    """
    Watch service paths and call on_change(service_name) when files change.

    Args:
        on_change: Callback(service_name) - called when files change.
                   "core" means all services should restart.
        debounce_ms: Milliseconds to wait after changes before triggering.
        project_root: Root of the project. Defaults to project root.
    """
    if project_root is None:
        project_root = get_project_root()

    # Get existing paths only
    all_paths = _get_existing_paths(project_root)

    if not all_paths:
        console.print("  [yellow]⚠ No paths to watch. File watching disabled.[/yellow]")
        # Sleep forever (or until cancelled)
        try:
            _ = await asyncio.Event().wait()
        except asyncio.CancelledError:
            pass
        return

    console.print(f"  [cyan]👁 Watching {len(all_paths)} paths for changes...[/cyan]")

    core_roots = [project_root / p for p in SERVICE_PATHS.get("core", [])]
    service_roots: dict[str, list[Path]] = {
        service: [project_root / p for p in paths] for service, paths in SERVICE_PATHS.items() if service != "core"
    }

    try:
        async for changes in _iter_path_changes(all_paths, debounce_ms=debounce_ms):
            if not changes:
                continue

            # Determine affected services
            changed_dirs = {Path(changed_path).parent for _change_type, changed_path in changes}

            # Check if core was affected
            if any(_changed_under(changed_dir, core_root) for changed_dir in changed_dirs for core_root in core_roots):
                # Core changed - restart all
                on_change("core")
            else:
                # Find which specific services changed
                affected: set[str] = set()
                for changed_dir in changed_dirs:
                    for service, roots in service_roots.items():
                        if any(_changed_under(changed_dir, root) for root in roots):
                            affected.add(service)
                            break

                for service in affected:
                    on_change(service)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        console.print(f"  [red]Watcher error: {e}[/red]")
        raise
