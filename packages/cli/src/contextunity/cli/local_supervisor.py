"""LocalSupervisor for orchestrating in-process and background services."""

from __future__ import annotations

import asyncio
import os
import signal
import socket
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from rich.console import Console

console = Console()

# Services that are managed by local supervisor
MANAGED_SERVICES = ["router", "brain", "worker", "view"]

# Services affected when core changes
CORE_AFFECTED_SERVICES = ["router", "brain", "worker", "view"]

# Single source of truth for subprocess module + gRPC ports.
# (Services themselves still bind fixed ports internally; this keeps CLI/TUI behavior/logs consistent.)
GRPC_SERVICE_SPECS: dict[str, tuple[str, int]] = {
    "router": ("contextunity.router.service.local", 50050),
    "brain": ("contextunity.brain.service.local", 50051),
    "worker": ("contextunity.worker.local", 50052),
}

VIEW_PORT = 8300

# Per-service log colors (Rich markup)
_SERVICE_COLORS: dict[str, str] = {
    "router": "cyan",
    "brain": "magenta",
    "worker": "yellow",
    "view": "green",
}

# Lines containing these substrings are suppressed from output
_SUPPRESSED_PATTERNS = (
    "WARNING: This is a development server",
    "Do not use it in a production setting",
    "For more information on production servers",
    "https://docs.djangoproject.com",
)


def _parse_host_port(endpoint: str) -> tuple[str, int] | None:
    """Parse ``host:port`` endpoint into tuple."""
    raw = endpoint.strip()
    if not raw or ":" not in raw:
        return None
    host, port_s = raw.rsplit(":", 1)
    host = host.strip()
    if not host:
        return None
    try:
        port = int(port_s)
    except ValueError:
        return None
    if not (1 <= port <= 65535):
        return None
    return host, port


def check_endpoint_reachable(endpoint: str, *, timeout_s: float = 0.8) -> tuple[bool, str]:
    """Best-effort TCP reachability probe for external service endpoint."""
    parsed = _parse_host_port(endpoint)
    if not parsed:
        return False, "invalid endpoint format (expected host:port)"
    host, port = parsed
    try:
        with socket.create_connection((host, port), timeout=timeout_s):
            return True, "reachable"
    except OSError as exc:
        return False, str(exc)


def redact_endpoint_for_display(endpoint: str) -> str:
    """Redact credentials from endpoint-like values while preserving host:port."""
    value = endpoint.strip()
    if not value:
        return value

    # URL form: scheme://user:pass@host:port/path?query
    if "://" in value:
        try:
            parts = urlsplit(value)
            netloc = parts.netloc
            if "@" in netloc:
                _userinfo, hostport = netloc.rsplit("@", 1)
                netloc = f"***@{hostport}"
            query = "***" if parts.query else ""
            fragment = "***" if parts.fragment else ""
            return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))
        except Exception:
            return "***"

    # host-style with embedded credentials: user:pass@host:port
    if "@" in value:
        _userinfo, hostport = value.rsplit("@", 1)
        return f"***@{hostport}"

    return value


def _setup_cli_logging() -> None:
    """Configure colored CLI logs once per process."""
    import logging

    from contextunity.core.logging import ContextUnitFormatter, setup_logging

    setup_logging(json_format=False, redact_secrets=True)

    class CLIColoredFormatter(ContextUnitFormatter):
        _SVC_NAMES = ("router", "brain", "worker", "shield", "zero", "view")
        COLORS = {
            "router": "\033[94m",  # blue
            "brain": "\033[95m",  # magenta
            "worker": "\033[92m",  # green
            "shield": "\033[91m",  # red
            "zero": "\033[96m",  # cyan
            "view": "\033[93m",  # yellow
        }
        RESET = "\033[0m"

        def format(self, record: logging.LogRecord) -> str:
            msg = super().format(record)
            if self.json_format:
                return msg

            svc = "core"
            for name in self._SVC_NAMES:
                if name in record.name:
                    svc = name
                    break

            color = self.COLORS.get(svc, "\033[97m")
            return f"{color}[{svc}]{self.RESET} {msg}"

    root_logger = logging.getLogger()
    for handler in root_logger.handlers:
        if not isinstance(handler, logging.StreamHandler):
            continue
        if getattr(handler, "_contextunity_cli_colored", False):
            continue
        old_fmt = handler.formatter
        new_fmt = CLIColoredFormatter(
            include_trace_id=getattr(old_fmt, "include_trace_id", True),
            json_format=getattr(old_fmt, "json_format", False),
            redact_secrets=getattr(old_fmt, "redact_secrets", True),
        )
        handler.setFormatter(new_fmt)
        setattr(handler, "_contextunity_cli_colored", True)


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
        self.grpc_servers = []
        self.subprocesses: dict[str, subprocess.Popen[bytes]] = {}
        self._shutdown_event = asyncio.Event()
        self._watcher_task: asyncio.Task[None] | None = None
        # Reader tasks keyed by service name, to avoid accumulating tasks across reloads.
        self._reader_tasks: dict[str, asyncio.Task[None]] = {}

        # Configure logging so embedded services (.local) output to console.
        _setup_cli_logging()
        # Apply CLI-driven runtime config once so embedded mode sees the same
        # environment as subprocess mode (Redis/Shield/Zero overrides).
        self._apply_runtime_env_from_cli()

    @staticmethod
    def _build_runtime_env_overrides() -> dict[str, str]:
        """Build canonical runtime env overrides from CliConfig."""
        from contextunity.cli.config import get_cli_config

        cli_config = get_cli_config()
        shield_url = cli_config.shield.url.strip() if cli_config.shield.enabled else ""
        zero_url = cli_config.zero.url.strip() if cli_config.zero.enabled else ""
        overrides: dict[str, str] = {
            "CU_LOCAL_MODE": "1",
            "PYTHONUNBUFFERED": "1",
            "REDIS_ENABLED": "1" if cli_config.redis.enabled else "0",
            # Empty REDIS_URL is intentional when Redis is disabled to prevent
            # stale inherited env values from forcing localhost fallback.
            "REDIS_URL": cli_config.redis.url if cli_config.redis.enabled else "",
            "CU_SHIELD_GRPC_URL": shield_url,
            "CU_ZERO_GRPC_URL": zero_url,
        }
        return overrides

    def _apply_runtime_env_from_cli(self) -> None:
        """Apply runtime overrides to current process (embedded mode)."""
        os.environ.update(self._build_runtime_env_overrides())
        # Reset cached config singletons so new env values are visible.
        # This prevents stale REDIS_URL/REDIS_ENABLED from earlier imports.
        try:
            from contextunity.core.config import reset_core_config as reset_shared_core_config

            reset_shared_core_config()
        except Exception:
            pass
        try:
            from contextunity.router.core.config.main import reset_core_config as reset_router_config

            reset_router_config()
        except Exception:
            pass
        try:
            from contextunity.brain.core.config.main import reset_core_config as reset_brain_config

            reset_brain_config()
        except Exception:
            pass
        try:
            from contextunity.worker.config import reset_config as reset_worker_config

            reset_worker_config()
        except Exception:
            pass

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

    async def start_grpc_servers(self, mode: str = "embedded"):
        """Initialize and start the lightweight gRPC servers.

        Args:
            mode: "embedded" for in-process, "subprocess" for external process.
        """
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
            console.print(f"[red]Failed to import local factories. Ensure all packages are installed: {e}[/red]")
            raise
        except Exception as e:
            console.print(f"[red]Error starting gRPC servers: {e}[/red]")
            raise

    async def _start_grpc_as_subprocess(self) -> None:
        """Start gRPC services as separate subprocesses for reload mode."""
        console.print("[cyan]Starting gRPC services as subprocesses...[/cyan]")

        for name, (module, _port) in GRPC_SERVICE_SPECS.items():
            proc = self._start_service_subprocess(
                name,
                [sys.executable, "-m", module],
                cwd=None,
            )
            self.subprocesses[name] = proc

        router_port = GRPC_SERVICE_SPECS["router"][1]
        brain_port = GRPC_SERVICE_SPECS["brain"][1]
        worker_port = GRPC_SERVICE_SPECS["worker"][1]
        console.print(
            "[green]"
            f"✓ gRPC services started as subprocesses (Brain :{brain_port}, Router :{router_port}, Worker :{worker_port})"
            "[/green]"
        )

    def _start_service_subprocess(
        self,
        name: str,
        cmd: list[str],
        cwd: str | None = None,
    ) -> subprocess.Popen[bytes]:
        """Start a service as a subprocess with colored output streaming."""
        env = os.environ.copy()
        env["CU_EMBEDDED"] = "0"
        env.update(self._build_runtime_env_overrides())

        console.print(f"[cyan]Starting {name} subprocess...[/cyan]")
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        # Start async log reader for this service
        task = asyncio.ensure_future(self._stream_output(name, proc))
        self._reader_tasks[name] = task
        return proc

    async def _stream_output(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Read subprocess stdout line-by-line and print with colored prefix."""
        if proc.stdout is None:
            return
        color = _SERVICE_COLORS.get(name, "white")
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
                if not text:
                    continue
                # Suppress noisy Django dev server warnings
                if any(p in text for p in _SUPPRESSED_PATTERNS):
                    continue
                console.print(f"{prefix} {text}")
        except (ValueError, OSError):
            pass  # pipe closed during shutdown

    def start_view_service(self, mode: str = "embedded"):
        """Spawn the Django development server as a subprocess.

        Args:
            mode: "embedded" for in-process, "subprocess" for external process.
        """
        env = os.environ.copy()
        env.update(self._build_runtime_env_overrides())
        env["CU_EMBEDDED"] = "0" if mode == "subprocess" else "1"

        view_cwd = Path.cwd() / "services" / "view"
        cwd = str(view_cwd) if view_cwd.exists() else None

        # Auto-apply migrations only if needed (--check returns 1 when unapplied)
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

        console.print("[cyan]Starting local View service (Django)...[/cyan]")
        python_cmd = (
            "import os; "
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
            "from django.core.management import execute_from_command_line; "
            f"execute_from_command_line(['django-admin', 'runserver', '{VIEW_PORT}', '--noreload'])"
        )
        proc = subprocess.Popen(
            [sys.executable, "-c", python_cmd],
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.subprocesses["view"] = proc
        self._reader_tasks["view"] = asyncio.ensure_future(self._stream_output("view", proc))
        console.print(f"[green]✓ Local View service started on port {VIEW_PORT}[/green]")

    def _setup_signal_handlers(self):
        loop = asyncio.get_running_loop()

        def _trigger_shutdown() -> None:
            self._shutdown_event.set()

        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, _trigger_shutdown)

    async def run_forever(self):
        """Run all services until interrupted."""
        self._setup_signal_handlers()

        if self.reload:
            await self._run_with_reload()
        else:
            await self._run_embedded()

    async def _run_embedded(self) -> None:
        """Run services embedded in the supervisor process."""
        self.print_external_services_status()
        await self.start_grpc_servers(mode="embedded")
        self.start_view_service(mode="embedded")

        console.print("\n[bold green]ContextUnity Local Platform is running. Press Ctrl+C to stop.[/bold green]\n")

        await self._shutdown_event.wait()

        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")
        await self.shutdown()

    async def _run_with_reload(self) -> None:
        """Run services as subprocesses with file watching for reload."""
        console.print("[yellow]⚠ RELOAD MODE ENABLED — services run as subprocesses[/yellow]")
        self.print_external_services_status()

        # Start all services as subprocesses
        await self.start_grpc_servers(mode="subprocess")
        self.start_view_service(mode="subprocess")

        console.print(
            "\n[bold green]ContextUnity Local Platform is running (reload mode). Press Ctrl+C to stop.[/bold green]\n"
        )

        # Start file watcher
        from contextunity.cli.watcher import watch_and_reload

        self._watcher_task = asyncio.create_task(watch_and_reload(on_change=self._on_file_change))

        # Wait for shutdown
        try:
            await self._shutdown_event.wait()
        finally:
            # Cancel watcher
            if self._watcher_task:
                self._watcher_task.cancel()
                try:
                    await self._watcher_task
                except asyncio.CancelledError:
                    pass

        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")
        await self.shutdown()

    def _on_file_change(self, service: str) -> None:
        """Handle file change event from watcher."""
        ts = datetime.now().strftime("%H:%M:%S")
        if service == "core":
            console.print(f"\n[yellow]🔄 [{ts}] Core changed — restarting all services...[/yellow]")
            self._restart_all_services()
        else:
            console.print(f"\n[yellow]🔄 [{ts}] {service} changed — restarting {service}...[/yellow]")
            self._restart_service(service)

    def _restart_service(self, name: str) -> None:
        """Restart a specific service subprocess."""
        if name not in self.subprocesses:
            console.print(f"[yellow]⚠ Unknown service: {name}[/yellow]")
            return

        # Cancel old stdout reader to avoid accumulating tasks during many reloads.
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
            # Let OS release the port before restarting
            import time

            time.sleep(0.5)

        # Get new command
        if name == "view":
            view_cwd = Path.cwd() / "services" / "view"
            cwd = str(view_cwd) if view_cwd.exists() else None
            python_cmd = (
                "import os; "
                "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
                "from django.core.management import execute_from_command_line; "
                f"execute_from_command_line(['django-admin', 'runserver', '{VIEW_PORT}', '--noreload'])"
            )
            cmd = [sys.executable, "-c", python_cmd]
        else:
            cwd = None
            module = GRPC_SERVICE_SPECS[name][0]
            cmd = [sys.executable, "-m", module]

        if cmd:
            env = os.environ.copy()
            env.update(self._build_runtime_env_overrides())
            env["CU_EMBEDDED"] = "0"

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

    def _restart_all_services(self) -> None:
        """Restart all service subprocesses."""
        for name in list(self.subprocesses.keys()):
            self._restart_service(name)
        console.print("[green]✓ All services restarted[/green]")

    async def shutdown(self):
        """Gracefully stop all managed services."""
        # Cancel output reader tasks
        for task in self._reader_tasks.values():
            task.cancel()
        self._reader_tasks.clear()

        # Stop Django and other subprocesses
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

        # Stop gRPC servers (if any running embedded)
        shutdown_tasks = []
        for srv in self.grpc_servers:
            shutdown_tasks.append(srv.stop(grace=3))

        if shutdown_tasks:
            await asyncio.gather(*shutdown_tasks)

        console.print("[green]All local services stopped.[/green]")
