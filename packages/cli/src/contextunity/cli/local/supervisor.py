"""LocalSupervisor — manages lifecycle of gracefully degraded local services."""

from __future__ import annotations

import asyncio
import importlib
import os
import signal
import subprocess
import time
from datetime import datetime
from typing import Awaitable, Protocol

from contextunity.cli.io_stdio import read_binary_line
from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_NAME,
    GRPC_SERVICE_SPECS,
    SERVICE_COLORS,
    SUPPRESSED_PATTERNS,
    build_service_command,
    build_service_env,
    check_endpoint_reachable,
    is_forge_available,
    redact_endpoint_for_display,
    setup_cli_logging,
)
from contextunity.cli.local.forge import start_forge_service
from contextunity.cli.local.mcp_brain_runtime import BrainLease
from contextunity.cli.local.mcp_supervisor import (
    ensure_mcp_brain,
    run_mcp_lifecycle,
    start_forge_mcp,
)
from contextunity.cli.local.runtime_env import build_runtime_env_overrides
from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext
from rich.console import Console

console = Console()


class ManagedGrpcServer(Protocol):
    """Lifecycle subset used by LocalSupervisor."""

    def start(self) -> Awaitable[object]: ...

    def stop(self, grace: float | None) -> Awaitable[object]: ...


class LocalSupervisor:
    """Manages the lifecycle of gracefully degraded local services.

    Responsibilities:
    - Activates CLI-owned local service configuration.
    - Starts asyncio gRPC servers.
    - Spawns background processes (like Django runserver) and streams output.
    - Ensures graceful shutdown of all processes on Ctrl+C.
    - Optionally watches for file changes and restarts services (reload mode).
    """

    def __init__(self, *, dev_mode: bool = False, mcp_mode: bool = False) -> None:
        self.dev_mode: bool = dev_mode
        self.mcp_mode = mcp_mode
        self.grpc_servers: list[ManagedGrpcServer] = []
        self.subprocesses: dict[str, subprocess.Popen[bytes]] = {}
        self.shutdown_event: asyncio.Event = asyncio.Event()
        self._watcher_task: asyncio.Task[None] | None = None
        self.reader_tasks: dict[str, asyncio.Task[None]] = {}
        self.mcp_brain_lease: BrainLease | None = None
        self._shutdown_started = False

        setup_cli_logging()
        self._apply_runtime_env_from_cli()

    # ── Environment ───────────────────────────────────────────

    def _apply_runtime_env_from_cli(self) -> None:
        """Apply runtime overrides to current process (embedded mode)."""
        from contextunity.cli.local.runtime_env import (
            apply_mcp_runtime_env_overrides,
            apply_runtime_env_overrides,
        )

        (apply_mcp_runtime_env_overrides if self.mcp_mode else apply_runtime_env_overrides)()
        for reset_path, reset_fn in (
            ("contextunity.core.config", "reset_core_config"),
            ("contextunity.router.core.config.main", "reset_core_config"),
            ("contextunity.brain.core.config.main", "reset_core_config"),
            ("contextunity.worker.config", "reset_config"),
        ):
            try:
                mod = importlib.import_module(reset_path)
                reset_callable = getattr(mod, reset_fn, None)
                if callable(reset_callable):
                    _ = reset_callable()
            except Exception:
                pass
        from contextunity.cli.local.activation import activate_all_local_service_configs

        activate_all_local_service_configs()

    # ── External services ─────────────────────────────────────

    @staticmethod
    def get_external_services_status() -> list[tuple[str, str, bool, str]]:
        """Return probe status for configured external services."""
        from contextunity.cli.config import get_cli_config

        cli_config = get_cli_config()
        services: list[tuple[str, str, bool, str]] = []
        for name, cfg in (("shield", cli_config.shield),):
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
            _ = await asyncio.gather(*(srv.start() for srv in self.grpc_servers))
        except ImportError as e:
            console.print(f"[red]Failed to import local factories: {e}[/red]")
            raise
        except Exception as e:
            console.print(f"[red]Error starting gRPC servers: {e}[/red]")
            raise

    async def _start_grpc_as_subprocess(self) -> None:
        """Start gRPC services as separate subprocesses for reload mode."""
        console.print("[cyan]Starting gRPC services as subprocesses...[/cyan]")
        for name in GRPC_SERVICE_SPECS:
            command, cwd = build_service_command(name)
            proc = self.start_service_subprocess(name, command, cwd=cwd)
            self.subprocesses[name] = proc

        ports = {k: v[1] for k, v in GRPC_SERVICE_SPECS.items()}
        console.print(
            "[green]✓ gRPC subprocesses (Brain :"
            + str(ports["brain"])
            + ", Router :"
            + str(ports["router"])
            + ", Worker :"
            + str(ports["worker"])
            + ")[/green]"
        )

    # ── Subprocess management ─────────────────────────────────

    def start_service_subprocess(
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
        self.reader_tasks[name] = asyncio.ensure_future(self.stream_output(name, proc))
        return proc

    async def stream_output(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Read subprocess stdout line-by-line and print with colored prefix."""
        stdout = proc.stdout
        if stdout is None:
            return
        color = SERVICE_COLORS.get(name, "white")
        prefix = f"[{color}]\\[{name}][/{color}]"
        loop = asyncio.get_running_loop()

        def _read_stdout_line() -> bytes:
            return read_binary_line(stdout)

        try:
            while proc.poll() is None:
                line_obj = await loop.run_in_executor(None, _read_stdout_line)
                if not line_obj:
                    break
                text = line_obj.decode("utf-8", errors="replace").rstrip()
                if not text or any(p in text for p in SUPPRESSED_PATTERNS):
                    continue
                console.print(f"{prefix} {text}")
        except (ValueError, OSError):
            pass

    # ── Forge dashboard service (delegated) ───────────────────

    def _start_forge(self, mode: str) -> None:
        if not is_forge_available():
            console.print("[yellow]Forge disabled: contextunity-forge is not installed[/yellow]")
            return
        start_forge_service(
            mode=mode,
            env_overrides=build_runtime_env_overrides(),
            subprocesses=self.subprocesses,
            reader_tasks=self.reader_tasks,
            stream_output_fn=self.stream_output,
        )

    def start_forge_mcp(
        self,
        mode: str,
        *,
        write_contract_context: LocalMcpWriteContractContext,
        write_enabled: bool,
    ) -> str:
        """Start Forge MCP using the lease authority established by the MCP lifecycle."""
        return start_forge_mcp(
            self,
            mode,
            write_contract_context=write_contract_context,
            write_enabled=write_enabled,
        )

    async def ensure_mcp_brain(self) -> bool:
        """Acquire this supervisor's lease on the shared local MCP Brain."""
        return await ensure_mcp_brain(self)

    # ── Run modes ─────────────────────────────────────────────

    async def run_forever(self):
        """Run all services until interrupted."""
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, self.shutdown_event.set)

        try:
            if self.dev_mode:
                await self._run_with_reload()
            else:
                await self._run_embedded()
        finally:
            await self.shutdown()

    async def run_mcp_forever(self) -> None:
        """Run the minimal local MCP slice: one Brain owner plus Forge MCP."""
        await run_mcp_lifecycle(self)

    async def _run_embedded(self) -> None:
        self.print_external_services_status()
        await self.start_grpc_servers(mode="embedded")
        self._start_forge(mode="embedded")
        console.print("\n[bold green]ContextUnity Local Platform is running. Press Ctrl+C to stop.[/bold green]\n")
        _ = await self.shutdown_event.wait()
        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")

    async def _run_with_reload(self) -> None:
        console.print("[yellow]⚠ RELOAD MODE ENABLED — services run as subprocesses[/yellow]")
        self.print_external_services_status()
        await self.start_grpc_servers(mode="subprocess")
        self._start_forge(mode="subprocess")
        console.print(
            "\n[bold green]ContextUnity Local Platform is running (DEV_MODE). Press Ctrl+C to stop.[/bold green]\n"
        )
        from contextunity.cli.watcher import watch_and_reload

        self._watcher_task = asyncio.create_task(watch_and_reload(on_change=self._on_file_change))
        try:
            _ = await self.shutdown_event.wait()
        finally:
            if self._watcher_task:
                _ = self._watcher_task.cancel()
                try:
                    _ = await self._watcher_task
                except asyncio.CancelledError:
                    pass
        console.print("\n[yellow]Shutdown signal received. Stopping services...[/yellow]")

    # ── Reload helpers ────────────────────────────────────────

    def _on_file_change(self, service: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        if service == "core":
            console.print(f"\n[yellow]🔄 [{ts}] Core changed — restarting all...[/yellow]")
            for name in list(self.subprocesses.keys()):
                self._restart_service(name)
        elif service in {"forge", "forge-mcp"}:
            console.print(f"\n[yellow]🔄 [{ts}] {service} changed — restarting forge stack...[/yellow]")
            self._restart_service("forge")
            if FORGE_JOBS_WORKER_NAME in self.subprocesses:
                self._restart_service(FORGE_JOBS_WORKER_NAME)
            if "forge-mcp" in self.subprocesses:
                self._restart_service("forge-mcp")
        else:
            console.print(f"\n[yellow]🔄 [{ts}] {service} changed — restarting...[/yellow]")
            self._restart_service(service)

    def _restart_service(self, name: str) -> None:
        if name not in self.subprocesses:
            return
        old_reader = self.reader_tasks.pop(name, None)
        if old_reader and not old_reader.done():
            _ = old_reader.cancel()

        proc = self.subprocesses[name]
        if proc.poll() is None:
            self._terminate_process(name, proc)
            time.sleep(0.5)

        cmd, cwd = build_service_command(name)
        if name in {"forge", "forge-mcp", FORGE_JOBS_WORKER_NAME}:
            from contextunity.cli.local.forge import build_forge_subprocess_env

            env = build_forge_subprocess_env()
        else:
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
        self.reader_tasks[name] = asyncio.ensure_future(self.stream_output(name, new_proc))
        console.print(f"[green]✓ {name} restarted[/green]")

    # ── Shutdown ──────────────────────────────────────────────

    def _terminate_process(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Terminate a managed subprocess process group and reap it."""
        if proc.poll() is not None:
            return

        console.print(f"[cyan]Stopping {name}...[/cyan]")
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, OSError):
            proc.terminate()

        try:
            _ = proc.wait(timeout=5)
            return
        except subprocess.TimeoutExpired:
            pass

        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (ProcessLookupError, OSError):
            proc.kill()

        try:
            _ = proc.wait(timeout=2)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError(f"Failed to stop {name}; pid {proc.pid} is still running") from error

    async def shutdown(self):
        """Stop every managed owner and preserve all cleanup failures."""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        errors: list[BaseException] = []

        for name, proc in list(self.subprocesses.items()):
            try:
                self._terminate_process(name, proc)
            except BaseException as error:
                errors.append(error)
            try:
                stopped = proc.poll() is not None
            except BaseException as error:
                errors.append(error)
                stopped = False
            if stopped:
                self.subprocesses.pop(name, None)

        reader_tasks = tuple(self.reader_tasks.values())
        for task in reader_tasks:
            _ = task.cancel()
        if reader_tasks:
            reader_results = await asyncio.gather(*reader_tasks, return_exceptions=True)
            errors.extend(
                result
                for result in reader_results
                if isinstance(result, BaseException) and not isinstance(result, asyncio.CancelledError)
            )
        self.reader_tasks.clear()

        if self.grpc_servers:

            async def _stop_server(server: ManagedGrpcServer) -> object:
                return await server.stop(grace=3)

            server_results = await asyncio.gather(
                *(_stop_server(srv) for srv in self.grpc_servers),
                return_exceptions=True,
            )
            errors.extend(result for result in server_results if isinstance(result, BaseException))

        if errors:
            self._shutdown_started = False
            raise BaseExceptionGroup("Local supervisor shutdown failed", errors)
        console.print("[green]All local services stopped.[/green]")
