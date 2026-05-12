"""View (Django) service lifecycle — migrations, startup, and subprocess management."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any

from contextunity.cli.local.env import VIEW_PORT, build_service_command
from rich.console import Console

console = Console()


def start_view_service(
    *,
    mode: str,
    env_overrides: dict[str, str],
    subprocesses: dict[str, subprocess.Popen[bytes]],
    reader_tasks: dict[str, asyncio.Task[None]],
    stream_output_fn: Callable[[str, subprocess.Popen[bytes]], Coroutine[Any, Any, None]],
) -> None:
    """Spawn the Django development server as a subprocess.

    Args:
        mode: "embedded" for in-process, "subprocess" for external process.
        env_overrides: Runtime env overrides from CLI config.
        subprocesses: Shared subprocess registry (mutated in-place).
        reader_tasks: Shared reader task registry (mutated in-place).
        stream_output_fn: Coroutine factory for log streaming.
    """
    import os

    env = os.environ.copy()
    env.update(env_overrides)
    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"

    view_cwd = Path.cwd() / "services" / "view"
    cwd = str(view_cwd) if view_cwd.exists() else None

    _auto_migrate(env=env, cwd=cwd)

    console.print("[cyan]Starting local View service (Django)...[/cyan]")
    cmd, cwd = build_service_command("view")
    # Override CU_EMBEDDED for embedded mode
    env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"
    proc = subprocess.Popen(
        cmd,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    subprocesses["view"] = proc
    reader_tasks["view"] = asyncio.ensure_future(stream_output_fn("view", proc))
    console.print(f"[green]✓ Local View service started on port {VIEW_PORT}[/green]")


def _auto_migrate(*, env: dict[str, str], cwd: str | None) -> None:
    """Auto-apply Django migrations only if needed (--check returns 1 when unapplied)."""
    check_cmd = (
        "import os; "
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
        "from django.core.management import execute_from_command_line; "
        "execute_from_command_line(['django-admin', 'migrate', '--check'])"
    )
    try:
        check = subprocess.run(
            [sys.executable, "-c", check_cmd],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )
        if check.returncode == 0:
            console.print("[green]✓ View migrations up to date[/green]")
        else:
            console.print("[cyan]Applying View migrations...[/cyan]")
            migrate_cmd = (
                "import os; "
                "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
                "from django.core.management import execute_from_command_line; "
                "execute_from_command_line(['django-admin', 'migrate', '--run-syncdb'])"
            )
            result = subprocess.run(
                [sys.executable, "-c", migrate_cmd],
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                console.print("[green]✓ Migrations applied[/green]")
            else:
                console.print(f"[yellow]⚠ Migration warning: {result.stderr.strip()[:200]}[/yellow]")
    except subprocess.TimeoutExpired:
        console.print("[yellow]⚠ Migration check timed out — skipping[/yellow]")
