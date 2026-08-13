"""LocalSupervisor — manages lifecycle of gracefully degraded local services."""

from __future__ import annotations

import asyncio
import importlib
import signal
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Awaitable, Protocol

from contextunity.cli.local.env import (
    FORGE_JOBS_WORKER_NAME,
    GRPC_SERVICE_SPECS,
    build_service_command,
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
from contextunity.cli.local.supervisor_process import (
    restart_service,
    shutdown_processes,
    start_service_subprocess,
    stream_output,
    terminate_process,
)
from contextunity.forge.mcp.write_contract import LocalMcpWriteContractContext
from rich.console import Console

console = Console()


class ManagedGrpcServer(Protocol):
    """Lifecycle subset used by LocalSupervisor."""

    def start(self) -> Awaitable[object]: ...

    def stop(self, grace: float | None) -> Awaitable[object]: ...


class LocalSupervisor:
    """Manages the lifecycle of gracefully degraded local services."""

    def __init__(
        self,
        *,
        dev_mode: bool = False,
        mcp_mode: bool = False,
        workspace_root: Path | None = None,
    ) -> None:
        self.dev_mode: bool = dev_mode
        self.mcp_mode = mcp_mode
        if mcp_mode and workspace_root is None:
            raise RuntimeError("Local MCP requires a validated Git worktree")
        self._workspace_root = workspace_root
        self.grpc_servers: list[ManagedGrpcServer] = []
        self.subprocesses: dict[str, subprocess.Popen[bytes]] = {}
        self.shutdown_event: asyncio.Event = asyncio.Event()
        self._watcher_task: asyncio.Task[None] | None = None
        self.reader_tasks: dict[str, asyncio.Task[None]] = {}
        self.mcp_brain_lease: BrainLease | None = None
        self._shutdown_started = False
        setup_cli_logging()
        self._apply_runtime_env_from_cli()

    @property
    def workspace_root(self) -> Path:
        """Return the root validated at MCP command entry."""
        if self._workspace_root is None:
            raise RuntimeError("Local MCP requires a validated Git worktree")
        return self._workspace_root

    def _apply_runtime_env_from_cli(self) -> None:
        """Apply runtime overrides to current process (embedded mode)."""
        from contextunity.cli.local.runtime_env import (
            apply_mcp_runtime_env_overrides,
            apply_runtime_env_overrides,
        )

        if self.mcp_mode:
            apply_mcp_runtime_env_overrides(workspace_root=self.workspace_root)
        else:
            apply_runtime_env_overrides()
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

    @staticmethod
    def get_external_services_status() -> list[tuple[str, str, bool, str]]:
        """Return probe status for configured external services."""
        from contextunity.cli.config import get_cli_config

        services: list[tuple[str, str, bool, str]] = []
        for name, cfg in (("shield", get_cli_config().shield),):
            if not cfg.enabled:
                continue
            endpoint = cfg.url.strip()
            if endpoint:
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

    async def start_grpc_servers(self, mode: str = "embedded") -> None:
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
        except ImportError as error:
            console.print(f"[red]Failed to import local factories: {error}[/red]")
            raise
        except Exception as error:
            console.print(f"[red]Error starting gRPC servers: {error}[/red]")
            raise

    async def _start_grpc_as_subprocess(self) -> None:
        """Start gRPC services as separate subprocesses for reload mode."""
        console.print("[cyan]Starting gRPC services as subprocesses...[/cyan]")
        for name in GRPC_SERVICE_SPECS:
            command, cwd = build_service_command(name)
            self.subprocesses[name] = self.start_service_subprocess(name, command, cwd=cwd)
        ports = {key: value[1] for key, value in GRPC_SERVICE_SPECS.items()}
        console.print(
            "[green]✓ gRPC subprocesses (Brain :"
            + str(ports["brain"])
            + ", Router :"
            + str(ports["router"])
            + ", Worker :"
            + str(ports["worker"])
            + ")[/green]"
        )

    def start_service_subprocess(
        self,
        name: str,
        cmd: list[str],
        cwd: str | None = None,
    ) -> subprocess.Popen[bytes]:
        """Start a service as a subprocess with colored output streaming."""
        proc, task = start_service_subprocess(
            name=name,
            cmd=cmd,
            cwd=cwd,
            stream_output_fn=self.stream_output,
        )
        self.reader_tasks[name] = task
        return proc

    async def stream_output(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Read subprocess stdout line-by-line and print with colored prefix."""
        await stream_output(name, proc)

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

    async def run_forever(self) -> None:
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

    def _on_file_change(self, service: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        if service == "core":
            console.print(f"\n[yellow]🔄 [{ts}] Core changed — restarting all...[/yellow]")
            for name in list(self.subprocesses):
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
        restart_service(
            name=name,
            subprocesses=self.subprocesses,
            reader_tasks=self.reader_tasks,
            stream_output_fn=self.stream_output,
        )

    def _terminate_process(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Terminate a managed subprocess process group and reap it."""
        terminate_process(name, proc)

    async def shutdown(self) -> None:
        """Stop every managed owner and preserve all cleanup failures."""
        if self._shutdown_started:
            return
        self._shutdown_started = True
        errors = await shutdown_processes(
            subprocesses=self.subprocesses,
            reader_tasks=self.reader_tasks,
        )
        if self.grpc_servers:

            async def _stop_server(server: ManagedGrpcServer) -> object:
                return await server.stop(grace=3)

            results = await asyncio.gather(
                *(_stop_server(server) for server in self.grpc_servers),
                return_exceptions=True,
            )
            errors.extend(result for result in results if isinstance(result, BaseException))
        if errors:
            self._shutdown_started = False
            raise BaseExceptionGroup("Local supervisor shutdown failed", errors)
        console.print("[green]All local services stopped.[/green]")
