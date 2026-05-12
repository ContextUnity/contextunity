"""TUI mode for LocalSupervisor — Textual app with per-service log tabs."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Mapping

from contextunity.cli.local_supervisor import (
    GRPC_SERVICE_SPECS,
    VIEW_PORT,
    LocalSupervisor,
    redact_endpoint_for_display,
)
from contextunity.cli.project_registry_schema import ProjectRegistration, extract_project_registrations
from contextunity.cli.tui_projects import ProjectCard, render_project_content
from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.logging import safe_log_value
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import (
    Footer,
    Header,
    RichLog,
    TabbedContent,
    TabPane,
)

SERVICES = ("router", "brain", "worker", "view")
logger = get_contextunit_logger(__name__)

_SUPPRESSED = (
    "WARNING: This is a development server",
    "Do not use it in a production setting",
    "For more information on production servers",
    "https://docs.djangoproject.com",
)

_SECRET_PATTERNS = ("secret", "key", "password", "token", "credential", "hmac")


def _mask_secret_value(value: str) -> str:
    """Mask secret value while preserving minimal prefix/suffix context."""
    if not value:
        return "(empty)"
    text = str(value)
    n = len(text)
    if n <= 4:
        return "*" * n
    suffix_len = 6 if n > 10 else 2
    return f"{text[:2]}***{text[-suffix_len:]}"


def _redact(field_name: str, value: str) -> str:
    if field_name.endswith("_url") or field_name == "url":
        return safe_log_value(redact_endpoint_for_display(value), redact=False)
    if any(p in field_name.lower() for p in _SECRET_PATTERNS):
        return _mask_secret_value(value)
    return safe_log_value(value, redact=False)


class SupervisorTUI(App[None]):
    """ContextUnity Local Platform — TUI."""

    TITLE = "ContextUnity Local Platform"
    CSS = """
    TabbedContent { height: 1fr; }
    TabPane { padding: 0; }
    RichLog { height: 1fr; scrollbar-size: 1 1; }
    #projects-scroll { height: 1fr; }
    #projects-row { height: 1fr; }
    """

    BINDINGS = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("R", "restart_all", "Restart"),
        Binding("m", "switch_tab('main')", "Main"),
        Binding("r", "switch_tab('router')", "Router"),
        Binding("b", "switch_tab('brain')", "Brain"),
        Binding("w", "switch_tab('worker')", "Worker"),
        Binding("v", "switch_tab('view')", "View"),
        Binding("c", "switch_tab('config')", "Config"),
        Binding("p", "show_projects", "Projects"),
    ]

    def __init__(self, reload: bool = False) -> None:
        super().__init__()
        self.reload = reload
        self._procs: dict[str, subprocess.Popen[bytes]] = {}
        self._stopping = False
        self._killed_pids: set[int] = set()
        self._known_projects: set[str] = set()
        self._recent_logs: dict[str, list[str]] = {svc: [] for svc in SERVICES}

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(id="tabs"):
            with TabPane("Main", id="main"):
                yield RichLog(id="log-main", highlight=True, markup=True, wrap=True)
            for svc in SERVICES:
                with TabPane(svc.capitalize(), id=svc):
                    yield RichLog(id=f"log-{svc}", highlight=True, markup=True, wrap=True)
            with TabPane("Config", id="config"):
                yield RichLog(id="config-log", highlight=True, markup=True, wrap=True)
            with TabPane("Projects", id="projects"):
                with ScrollableContainer(id="projects-scroll"):
                    yield Horizontal(id="projects-row")
        yield Footer()

    async def on_mount(self) -> None:
        self._log_main("ContextUnity Local Platform starting...")
        self._render_config()
        self._start_services()

    async def on_unmount(self) -> None:
        self._stopping = True
        self._stop_all()

    def action_switch_tab(self, tab_id: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab_id

    def action_show_projects(self) -> None:
        """Switch to Projects tab and refresh."""
        self.query_one("#tabs", TabbedContent).active = "projects"
        self._load_projects()

    def action_restart_all(self) -> None:
        self._log_main("[yellow]Restarting all services...[/yellow]")
        self._stop_all()
        self._killed_pids.clear()
        self._start_services()

    # ── Services ──────────────────────────────────────────────

    def _start_services(self) -> None:
        env = os.environ.copy()
        env.update(LocalSupervisor._build_runtime_env_overrides())
        env["CU_EMBEDDED"] = "0"
        self._log_external_services()

        grpc_services = {name: module for name, (module, _port) in GRPC_SERVICE_SPECS.items()}

        for name, module in grpc_services.items():
            self._start_subprocess(name, [sys.executable, "-m", module], env=env)

        view_cwd = Path.cwd() / "services" / "view"
        cwd = str(view_cwd) if view_cwd.exists() else None
        view_env = env.copy()
        view_env["DJANGO_SETTINGS_MODULE"] = "config.settings"

        python_cmd = (
            "import os; "
            "os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings'); "
            "from django.core.management import execute_from_command_line; "
            f"execute_from_command_line(['django-admin', 'runserver', '{VIEW_PORT}', '--noreload'])"
        )
        self._start_subprocess("view", [sys.executable, "-c", python_cmd], env=view_env, cwd=cwd)
        self._log_main("[green]All services started.[/green]")

    def _start_subprocess(
        self,
        name: str,
        cmd: list[str],
        *,
        env: dict[str, str] | None = None,
        cwd: str | None = None,
    ) -> None:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self._procs[name] = proc
        self._log_main(f"[cyan]Started {name} (pid={proc.pid})[/cyan]")
        self._read_subprocess(name, proc)

    @work(thread=True, exclusive=False, group="readers")
    def _read_subprocess(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        if proc.stdout is None:
            return
        try:
            for raw_line in iter(proc.stdout.readline, b""):
                if self._stopping:
                    break
                text = raw_line.decode("utf-8", errors="replace").rstrip()
                if not text or any(p in text for p in _SUPPRESSED):
                    continue
                self.call_from_thread(self._write_service_log, name, text)
        except (ValueError, OSError):
            pass
        finally:
            exit_code = proc.poll()
            if exit_code is None or self._stopping:
                return
            # Negative exit = killed by signal (SIGTERM=-15, SIGKILL=-9).
            # Expected during restart — only log real crashes (code > 0).
            if proc.pid in self._killed_pids:
                return
            if exit_code > 0:
                reason = self._summarize_crash_reason(name)
                self.call_from_thread(
                    self._log_main,
                    f"[red]{name} crashed (exit {exit_code})[/red]{reason}",
                )

    def _stop_all(self) -> None:
        # Mark all PIDs as intentionally killed before sending signals
        for proc in self._procs.values():
            if proc.poll() is None:
                self._killed_pids.add(proc.pid)
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                except (ProcessLookupError, OSError):
                    proc.terminate()
        for name, proc in self._procs.items():
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._log_main(f"[yellow]{name} didn't stop in 5s, sending SIGKILL[/yellow]")
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except (ProcessLookupError, OSError):
                    proc.kill()
        self._procs.clear()

    # ── Log helpers ───────────────────────────────────────────

    def _log_main(self, text: str) -> None:
        try:
            self.query_one("#log-main", RichLog).write(text)
        except Exception:
            pass

    def _write_service_log(self, name: str, text: str) -> None:
        if name in self._recent_logs:
            lines = self._recent_logs[name]
            lines.append(text)
            if len(lines) > 40:
                del lines[: len(lines) - 40]
        try:
            self.query_one(f"#log-{name}", RichLog).write(text)
        except Exception:
            pass

    def _summarize_crash_reason(self, name: str) -> str:
        """Return user-facing crash hint using recent service output."""
        lines = self._recent_logs.get(name, [])
        lowered = [line.lower() for line in lines]
        for line in lowered:
            if "port is already in use" in line or "address already in use" in line:
                return " [yellow](Port already in use)[/yellow]"

        for raw in reversed(lines):
            if raw.strip():
                return f" [yellow](last log: {raw})[/yellow]"
        return ""

    def _log_external_services(self) -> None:
        statuses = LocalSupervisor.get_external_services_status()
        if not statuses:
            return
        self._log_main("[cyan]External services:[/cyan]")
        for name, endpoint, ok, detail in statuses:
            display_endpoint = redact_endpoint_for_display(endpoint)
            if ok:
                self._log_main(f"[green]✓ {name}[/green] {display_endpoint} ({detail})")
            else:
                self._log_main(f"[yellow]⚠ {name}[/yellow] {display_endpoint} ({detail})")

    # ── Projects tab ──────────────────────────────────────────

    @work(thread=True, exclusive=True, group="projects")
    def _load_projects(self) -> None:
        """Load projects once (called on first tab visit or manual refresh)."""
        self.call_from_thread(self._refresh_projects)

    def _refresh_projects(self) -> None:
        try:
            projects = self._introspect_via_grpc()
            for proj in projects:
                pid = proj.get("project_id", "")
                if not pid:
                    continue
                if pid not in self._known_projects:
                    self._known_projects.add(pid)
                    self._mount_project_card(pid, proj)
                else:
                    self._update_project_card(pid, proj)
        except Exception:
            pass

    @staticmethod
    def _introspect_via_grpc() -> list[ProjectRegistration]:
        """Call IntrospectRegistrations on the local Router via gRPC."""
        import grpc
        from contextunity.core import router_pb2_grpc
        from contextunity.core.config import get_core_config
        from contextunity.core.contextunit_pb2 import ContextUnit
        from contextunity.core.permissions import Permissions
        from contextunity.core.signing import get_signing_backend
        from contextunity.core.token_utils import create_grpc_metadata_with_token
        from contextunity.core.tokens import mint_service_token
        from google.protobuf import struct_pb2

        config = get_core_config()
        router_url = config.router_url or "localhost:50050"

        # Mint short-lived HMAC token (cached and auto-refreshed)
        token = mint_service_token(
            "tui-introspect",
            permissions=(Permissions.ROUTER_INTROSPECT,),
            allowed_tenants=("*",),
            ttl_s=60,
        )

        try:
            backend = get_signing_backend(project_id="tui-introspect")
            metadata = create_grpc_metadata_with_token(token, backend=backend)

            channel = grpc.insecure_channel(router_url)
            stub = router_pb2_grpc.RouterServiceStub(channel)

            payload = struct_pb2.Struct()
            unit = ContextUnit(payload=payload)

            response = stub.IntrospectRegistrations(unit, metadata=metadata, timeout=3)

            from google.protobuf.json_format import MessageToDict

            result_raw = MessageToDict(response.payload)
            channel.close()
            if not isinstance(result_raw, Mapping):
                return []
            return extract_project_registrations(result_raw)
        except grpc.RpcError as exc:
            logger.debug("TUI introspection RPC failed: %s", exc)
            return []
        except Exception as exc:
            logger.warning("TUI introspection setup failed: %s", exc)
            return []

    def _mount_project_card(self, project_id: str, data: ProjectRegistration) -> None:
        card = ProjectCard(
            render_project_content(project_id, data),
            id=f"proj-{project_id}",
        )
        row = self.query_one("#projects-row", Horizontal)
        row.mount(card)
        self._log_main(f"[green]Project registered: {project_id}[/green]")

    def _update_project_card(self, project_id: str, data: ProjectRegistration) -> None:
        try:
            card = self.query_one(f"#proj-{project_id}", ProjectCard)
            card.update(render_project_content(project_id, data))
        except Exception:
            pass

    # ── Config tab ────────────────────────────────────────────

    def _render_config(self) -> None:
        log = self.query_one("#config-log", RichLog)

        try:
            from contextunity.cli.config import _CLI_FALLBACK_DIRS, get_cli_config
            from contextunity.core.config import ServiceConfig, get_env
            from contextunity.core.config.loader import _SYSTEM_CONFIG_DIR
            from contextunity.core.config.models import SharedSecurityConfig

            config = get_cli_config()

            # ── Environment & Paths ──
            cwd = Path.cwd()
            cu_config_dir = get_env("CU_CONFIG_DIR")

            log.write("[bold]Working Directory & Config Resolution[/bold]")
            log.write("─" * 50)
            log.write(f"  [cyan]CWD[/cyan] = {cwd}")
            log.write(f"  [cyan]CU_CONFIG_DIR[/cyan] = {cu_config_dir or '[dim]not set[/dim]'}")

            # Show effective search chain
            if cu_config_dir:
                search_dirs = [Path(cu_config_dir)]
            else:
                search_dirs = list(_CLI_FALLBACK_DIRS)
            search_dirs.append(_SYSTEM_CONFIG_DIR)

            log.write("")
            log.write("[bold]Config Search Chain[/bold] (CLI)")
            log.write("─" * 50)
            for i, d in enumerate(search_dirs, 1):
                exists = d.exists()
                marker = "[green]✓[/green]" if exists else "[dim]✗[/dim]"
                log.write(f"  {i}. {marker} {d}")

            # Show found config files
            log.write("")
            log.write("[bold]Discovered Config Files[/bold]")
            log.write("─" * 50)
            found_any = False
            for d in search_dirs:
                if not d.exists():
                    continue
                for ext in (".yml", ".toml"):
                    for f in sorted(d.glob(f"*{ext}")):
                        found_any = True
                        log.write(f"  [green]●[/green] {f}")
            if not found_any:
                log.write("  [dim]No config files found[/dim]")

            # ── .env ──
            env_file = cwd / ".env"
            log.write("")
            log.write("[bold].env[/bold]")
            log.write("─" * 50)
            if env_file.exists():
                log.write(f"  [green]●[/green] {env_file} ({env_file.stat().st_size} bytes)")
            else:
                log.write(f"  [dim]✗[/dim] {env_file} [dim](not found)[/dim]")

            # ── Resolved Values ──
            log.write("")
            log.write("[bold]Resolved Configuration[/bold]")
            log.write("─" * 50)

            for field_name, field_info in ServiceConfig.model_fields.items():
                value = getattr(config, field_name, None)
                if hasattr(value, "model_fields"):
                    continue
                display = _redact(field_name, str(value))
                log.write(f"  [cyan]{field_name}[/cyan] = {display}")

            log.write("")
            log.write("[bold]Security[/bold]")
            log.write("─" * 50)

            for field_name in SharedSecurityConfig.model_fields:
                value = getattr(config.security, field_name, None)
                display = _redact(field_name, str(value))
                log.write(f"  [cyan]{field_name}[/cyan] = {display}")

        except ConfigurationError as e:
            log.write(f"[red]Failed to load config: {e}[/red]")


def run_tui(*, reload: bool = False) -> None:
    SupervisorTUI(reload=reload).run()
