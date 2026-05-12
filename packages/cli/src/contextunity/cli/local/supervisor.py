"""LocalSupervisor — manages lifecycle of gracefully degraded local services."""

from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

from contextunity.cli.local.env import (
    GRPC_SERVICE_SPECS,
    SERVICE_COLORS,
    SUPPRESSED_PATTERNS,
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
    redact_endpoint_for_display,
    setup_cli_logging,
)
from contextunity.cli.local.view import start_view_service
from rich.console import Console

console = Console()


class LocalSupervisor:
    """Manages the lifecycle of gracefully degraded local services.

    Responsibilities:
    - Sets environment variables (e.g. CU_LOCAL_MODE).
    - Starts asyncio gRPC servers.
    - Spawns background processes (like Django runserver) and streams output.
    - Ensures graceful shutdown of all processes on Ctrl+C.
    - Optionally watches for file changes and restarts services (reload mode).
    """

    def __init__(self, reload: bool = False):
        self.reload = reload
        self.grpc_servers: list = []
        self.subprocesses: dict[str, subprocess.Popen[bytes]] = {}
        self._shutdown_event = asyncio.Event()
        self._watcher_task: asyncio.Task[None] | None = None
        self._reader_tasks: dict[str, asyncio.Task[None]] = {}

        setup_cli_logging()
        self._apply_runtime_env_from_cli()

    # ── Environment ───────────────────────────────────────────

    @staticmethod
    def _build_runtime_env_overrides() -> dict[str, str]:
        """Build canonical runtime env overrides from CliConfig."""
        from contextunity.cli.config import get_cli_config

        cli_config = get_cli_config()
        shield_url = cli_config.shield.url.strip() if cli_config.shield.enabled else ""
        zero_url = cli_config.zero.url.strip() if cli_config.zero.enabled else ""
        return {
            "CU_LOCAL_MODE": "1",
            "PYTHONUNBUFFERED": "1",
            "REDIS_ENABLED": "1" if cli_config.redis.enabled else "0",
            "REDIS_URL": cli_config.redis.url if cli_config.redis.enabled else "",
            "CU_SHIELD_GRPC_URL": shield_url,
            "CU_ZERO_GRPC_URL": zero_url,
        }

    def _apply_runtime_env_from_cli(self) -> None:
        """Apply runtime overrides to current process (embedded mode)."""
        os.environ.update(self._build_runtime_env_overrides())
        for reset_path, reset_fn in (
            ("contextunity.core.config", "reset_core_config"),
            ("contextunity.router.core.config.main", "reset_core_config"),
            ("contextunity.brain.core.config.main", "reset_core_config"),
            ("contextunity.worker.config", "reset_config"),
        ):
            try:
                mod = __import__(reset_path, fromlist=[reset_fn])
                getattr(mod, reset_fn)()
            except Exception:
                pass

    # ── External services ─────────────────────────────────────

    @staticmethod
    def get_external_services_status() -> list[tuple[str, str, bool, str]]:
        """Return probe status for configured external services."""
        from contextunity.cli.config import get_cli_config

        cli_config = get_cli_config()
        services: list[tuple[str, str, bool, str]] = []
        for name, cfg in (("shield", cli_config.shield), ("zero", cli_config.zero)):
            if not cfg.enabled:
                continue
            endpoint = cfg.url.strip()
            if not endpoint:
                continue
            ok, detail = check_endpoint_reachable(endpoint)
            services.append((name, endpoint, ok, detail))
        return services

    @staticmethod
    def print_external_services_status() -> None:
        """Print external service reachability summary."""
        statuses = LocalSupervisor.get_external_services_status()
        if not statuses:
            return
        console.print("[cyan]External services:[/cyan]")
        for name, endpoint, ok, detail in statuses:
            display_endpoint = redact_endpoint_for_display(endpoint)
            if ok:
                console.print(f"  [green]✓ {name}[/green] {display_endpoint} ({detail})")
            else:
                console.print(f"  [yellow]⚠ {name}[/yellow] {display_endpoint} ({detail})")

    # ── gRPC servers ──────────────────────────────────────────

    async def start_grpc_servers(self, mode: str = "embedded"):
        """Initialize and start the lightweight gRPC servers."""
        if mode == "subprocess":
            await self._start_grpc_as_subprocess()
            return

        try:
            from contextunity.brain.service.local import create_local_brain
            from contextunity.router.service.local import create_local_router
            from contextunity.worker.local import create_local_worker

            console.print("[cyan]Initializing local gRPC factories...[/cyan]")
            brain_srv = await create_local_brain()
            router_srv = await create_local_router()
            worker_srv = await create_local_worker()
            self.grpc_servers.extend([brain_srv, router_srv, worker_srv])
            await asyncio.gather(*(srv.start() for srv in self.grpc_servers))
        except ImportError as e:
            console.print(f"[red]Failed to import local factories: {e}[/red]")
            raise
        except Exception as e:
            console.print(f"[red]Error starting gRPC servers: {e}[/red]")
            raise

    async def _start_grpc_as_subprocess(self) -> None:
        """Start gRPC services as separate subprocesses for reload mode."""
        console.print("[cyan]Starting gRPC services as subprocesses...[/cyan]")
        for name, (module, _port) in GRPC_SERVICE_SPECS.items():
            proc = self._start_service_subprocess(name, [sys.executable, "-m", module], cwd=None)
            self.subprocesses[name] = proc

        ports = {k: v[1] for k, v in GRPC_SERVICE_SPECS.items()}
        console.print(
            f"[green]✓ gRPC subprocesses (Brain :{ports['brain']}, "
            f"Router :{ports['router']}, Worker :{ports['worker']})[/green]"
        )

    # ── Subprocess management ─────────────────────────────────

    def _start_service_subprocess(
        self,
        name: str,
        cmd: list[str],
        cwd: str | None = None,
    ) -> subprocess.Popen[bytes]:
        """Start a service as a subprocess with colored output streaming."""
        env = build_service_env()
        console.print(f"[cyan]Starting {name} subprocess...[/cyan]")
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self._reader_tasks[name] = asyncio.ensure_future(self._stream_output(name, proc))
        return proc

    async def _stream_output(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Read subprocess stdout line-by-line and print with colored prefix."""
        if proc.stdout is None:
            return
        color = SERVICE_COLORS.get(name, "white")
        prefix = f"[{color}]\\[{name}][/{color}]"
        loop = asyncio.get_running_loop()
        try:
            while proc.poll() is None:
                if proc.stdout is None:
                    break
                line = await loop.run_in_executor(None, proc.stdout.readline)
                if not line:
                    break
                text = line.decode("utf-8", errors="replace").rstrip()
                if not text or any(p in text for p in SUPPRESSED_PATTERNS):
                    continue
                console.print(f"{prefix} {text}")
        except (ValueError, OSError):
            pass

    # ── View service (delegated) ──────────────────────────────

    def _start_view(self, mode: str) -> None:
        start_view_service(
            mode=mode,
            env_overrides=self._build_runtime_env_overrides(),
            subprocesses=self.subprocesses,
            reader_tasks=self._reader_tasks,
            stream_output_fn=self._stream_output,
        )

    # ── Run modes ─────────────────────────────────────────────

    async def run_forever(self):
        """Run all services until interrupted."""
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self._shutdown_event.set)

        if self.reload:
            await self._run_with_reload()
        else:
            await self._run_embedded()

    async def _run_embedded(self) -> None:
        self.print_external_services_status()
        await self.start_grpc_servers(mode="embedded")
        self._start_view(mode="embedded")
        console.print("\n[bold green]ContextUnity Local Platform is running. Press Ctrl+C to stop.[/bold green]\n")
        await self._shutdown_event.wait()
        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")
        await self.shutdown()

    async def _run_with_reload(self) -> None:
        console.print("[yellow]⚠ RELOAD MODE ENABLED — services run as subprocesses[/yellow]")
        self.print_external_services_status()
        await self.start_grpc_servers(mode="subprocess")
        self._start_view(mode="subprocess")
        console.print(
            "\n[bold green]ContextUnity Local Platform is running (reload mode). Press Ctrl+C to stop.[/bold green]\n"
        )
        from contextunity.cli.watcher import watch_and_reload

        self._watcher_task = asyncio.create_task(watch_and_reload(on_change=self._on_file_change))
        try:
            await self._shutdown_event.wait()
        finally:
            if self._watcher_task:
                self._watcher_task.cancel()
                try:
                    await self._watcher_task
                except asyncio.CancelledError:
                    pass
        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")
        await self.shutdown()

    # ── Reload helpers ────────────────────────────────────────

    def _on_file_change(self, service: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        if service == "core":
            console.print(f"\n[yellow]🔄 [{ts}] Core changed — restarting all...[/yellow]")
            for name in list(self.subprocesses.keys()):
                self._restart_service(name)
        else:
            console.print(f"\n[yellow]🔄 [{ts}] {service} changed — restarting...[/yellow]")
            self._restart_service(service)

    def _restart_service(self, name: str) -> None:
        if name not in self.subprocesses:
            return
        old_reader = self._reader_tasks.pop(name, None)
        if old_reader and not old_reader.done():
            old_reader.cancel()

        proc = self.subprocesses[name]
        if proc.poll() is None:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (ProcessLookupError, OSError):
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    proc.kill()
            time.sleep(0.5)

        cmd, cwd = build_service_command(name)
        env = build_service_env()
        new_proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.subprocesses[name] = new_proc
        self._reader_tasks[name] = asyncio.ensure_future(self._stream_output(name, new_proc))
        console.print(f"[green]✓ {name} restarted[/green]")

    # ── Shutdown ──────────────────────────────────────────────

    async def shutdown(self):
        """Gracefully stop all managed services."""
        for task in self._reader_tasks.values():
            task.cancel()
        self._reader_tasks.clear()

        for name, proc in self.subprocesses.items():
            if proc.poll() is None:
                console.print(f"[cyan]Stopping {name}...[/cyan]")
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except (ProcessLookupError, OSError):
                    proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                    except (ProcessLookupError, OSError):
                        proc.kill()
        self.subprocesses.clear()

        if self.grpc_servers:
            await asyncio.gather(*(srv.stop(grace=3) for srv in self.grpc_servers))
        console.print("[green]All local services stopped.[/green]")
