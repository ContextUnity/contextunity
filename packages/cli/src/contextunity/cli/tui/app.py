"""TUI mode for LocalSupervisor — Textual app with per-service log tabs."""

from __future__ import annotations

import asyncio
import signal
import subprocess
import threading
from typing import ClassVar, override

from contextunity.cli.io_stdio import read_binary_line
from contextunity.cli.local import (
    LocalSupervisor,
    redact_endpoint_for_display,
)
from contextunity.cli.local.env import managed_services, restart_targets_for_change
from contextunity.cli.tui.config import render_config_tab
from contextunity.cli.tui.projects import (
    ProjectCard,
    introspect_registrations,
    render_project_content,
)
from contextunity.cli.tui.services import ServiceProcessManager
from contextunity.cli.tui.widgets import BufferedRichLog
from contextunity.router.service.introspection_contract import IntrospectionProjectWire
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import (
    Footer,
    Header,
    RichLog,
    TabbedContent,
    TabPane,
)

_SUPPRESSED = (
    "WARNING: This is a development server",
    "Do not use it in a production setting",
    "For more information on production servers",
    "https://docs.djangoproject.com",
)


class SupervisorTUI(App[None]):
    """ContextUnity Local Platform — TUI."""

    TITLE: str | None = "ContextUnity Local Platform"
    CSS: ClassVar[str] = """
    TabbedContent { height: 1fr; }
    TabPane { padding: 0; }
    RichLog { height: 1fr; scrollbar-size: 1 1; }
    #projects-scroll { height: 1fr; }
    #projects-row { height: 1fr; }
    """

    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("R", "restart_all", "Restart"),
        Binding("m", "switch_tab('main')", "Main"),
        Binding("r", "switch_tab('router')", "Router"),
        Binding("b", "switch_tab('brain')", "Brain"),
        Binding("w", "switch_tab('worker')", "Worker"),
        Binding("v", "switch_tab('forge')", "Forge"),
        Binding("c", "switch_tab('config')", "Config"),
        Binding("p", "show_projects", "Projects"),
    ]

    def __init__(self, *, dev_mode: bool = False) -> None:
        super().__init__()
        self.dev_mode: bool = dev_mode
        self._svc: ServiceProcessManager = ServiceProcessManager(on_log=self._log_main)
        self._services: tuple[str, ...] = managed_services()
        self._stopping: bool = False
        self._installed_signals: list[signal.Signals] = []
        self._known_projects: set[str] = set()
        self._watcher_task: asyncio.Task[None] | None = None

        from contextunity.cli.config import get_cli_config

        self._max_log_lines: int = get_cli_config().cli.tui.max_log_lines

    # ── Layout ────────────────────────────────────────────────

    @override
    def compose(self) -> ComposeResult:
        ml = self._max_log_lines
        yield Header()
        with TabbedContent(id="tabs"):
            with TabPane("Main", id="main"):
                yield BufferedRichLog(
                    id="log-main",
                    highlight=True,
                    markup=True,
                    wrap=True,
                    max_lines=ml,
                    max_buffer=ml,
                )
            for svc in self._services:
                with TabPane(svc.capitalize(), id=svc):
                    yield BufferedRichLog(
                        id=f"log-{svc}",
                        highlight=True,
                        markup=True,
                        wrap=True,
                        max_lines=ml,
                        max_buffer=ml,
                    )
            with TabPane("Config", id="config"):
                yield RichLog(id="config-log", highlight=True, markup=True, wrap=True, max_lines=ml)
            with TabPane("Projects", id="projects"):
                with ScrollableContainer(id="projects-scroll"):
                    yield Horizontal(id="projects-row")
        yield Footer()

    # ── Lifecycle ─────────────────────────────────────────────

    async def on_mount(self) -> None:
        self._log_main("ContextUnity Local Platform starting...")
        render_config_tab(self.query_one("#config-log", RichLog))
        self._log_external_services()
        for name, proc in self._svc.start_all(self._services).items():
            self._start_reader(name, proc)
        self._log_main("[green]All services started.[/green]")
        self._install_signal_handlers()
        if self.dev_mode:
            self._start_watcher()

    def _install_signal_handlers(self) -> None:
        """Route terminal-close / kill signals into a clean Textual exit.

        Textual handles SIGINT itself, but SIGHUP (terminal closed) and SIGTERM
        would otherwise terminate the TUI without running on_unmount — orphaning
        the managed subprocesses. Because forge is spawned with
        start_new_session=True it is detached from the controlling terminal and
        survives SIGHUP, so it would keep holding its port. Funnelling these
        signals through self.exit() guarantees the graceful shutdown path runs.
        """
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGHUP):
            try:
                loop.add_signal_handler(sig, self._on_term_signal, sig)
                self._installed_signals.append(sig)
            except (NotImplementedError, ValueError, OSError):
                pass

    def _on_term_signal(self, sig: signal.Signals) -> None:
        if self._stopping:
            return
        self._log_main(f"[yellow]Received {sig.name} — shutting down...[/yellow]")
        self.exit()

    async def on_unmount(self) -> None:
        self._stopping = True
        loop = asyncio.get_running_loop()
        for sig in self._installed_signals:
            try:
                loop.remove_signal_handler(sig)
            except (NotImplementedError, ValueError, OSError):
                pass
        self._installed_signals.clear()
        if self._watcher_task and not self._watcher_task.done():
            _ = self._watcher_task.cancel()
            try:
                _ = await self._watcher_task
            except asyncio.CancelledError:
                pass
        # Close pipes first to unblock reader threads, then terminate/reap in a
        # worker thread so Textual exit waits for ports to be released.
        self._svc.close_pipes()
        await asyncio.to_thread(self._svc.stop_all)

    # ── Actions ───────────────────────────────────────────────

    def action_switch_tab(self, tab_id: str) -> None:
        if tab_id == "forge" and tab_id not in self._services:
            self._log_main("[yellow]Forge disabled: contextunity-forge is not installed[/yellow]")
            return
        self.query_one("#tabs", TabbedContent).active = tab_id

    def action_show_projects(self) -> None:
        """Switch to Projects tab and refresh."""
        self.query_one("#tabs", TabbedContent).active = "projects"

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        """Refresh projects whenever the Projects tab is activated."""
        if event.pane and event.pane.id == "projects":
            _ = self._load_projects()

    def action_restart_all(self) -> None:
        _ = self._do_restart("core")

    # ── File watcher ──────────────────────────────────────────

    def _start_watcher(self) -> None:
        """Start async file watcher that restarts services on source changes."""
        from contextunity.cli.watcher import watch_and_reload

        self._watcher_task = asyncio.create_task(
            watch_and_reload(
                on_change=self._on_file_change,
            )
        )
        self._log_main("[cyan]👁 File watcher enabled (DEV_MODE)[/cyan]")

    def _on_file_change(self, service: str) -> None:
        """Handle file change event from watcher.

        Called from the async watcher task (event loop) — schedules
        blocking restart work into a @work thread.
        """
        if self._stopping:
            return
        _ = self._do_restart(service)

    @work(thread=True, exclusive=True, group="restarter")
    def _do_restart(self, service: str) -> None:
        """Execute blocking restart in a worker thread."""
        targets = restart_targets_for_change(service, self._services)
        if not targets:
            return
        label = "Core" if service == "core" else service
        self.call_from_thread(self._log_main, f"[yellow]🔄 {label} changed — restarting...[/yellow]")
        for svc in targets:
            proc = self._svc.restart_one(svc)
            self._start_reader(svc, proc)

    # ── Subprocess I/O ────────────────────────────────────────

    def _start_reader(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Start a daemon thread to stream subprocess output.

        Uses plain daemon threads instead of Textual @work so that
        Textual's shutdown sequence does not block waiting for readers
        to finish.  Daemon threads are killed when the interpreter exits.
        """
        t = threading.Thread(
            target=self._reader_loop,
            args=(name, proc),
            daemon=True,
            name=f"reader-{name}",
        )
        t.start()

    def _reader_loop(self, name: str, proc: subprocess.Popen[bytes]) -> None:
        """Read subprocess stdout line-by-line (runs in daemon thread)."""
        stdout = proc.stdout
        if stdout is None:
            return
        try:

            def _read_stdout_line() -> bytes:
                return read_binary_line(stdout)

            while proc.poll() is None:
                if self._stopping:
                    break
                raw_line = _read_stdout_line()
                if not raw_line:
                    break
                text = raw_line.decode("utf-8", errors="replace").rstrip()
                if not text or any(p in text for p in _SUPPRESSED):
                    continue
                if self._stopping:
                    break
                try:
                    self.call_from_thread(self._write_service_log, name, text)
                except Exception:
                    break
        except (ValueError, OSError):
            pass
        finally:
            if self._stopping:
                return
            exit_code = proc.poll()
            if exit_code is None:
                return
            if self._svc.is_intentionally_killed(proc.pid):
                return
            if exit_code > 0:
                reason = self._summarize_crash_reason(name)
                try:
                    self.call_from_thread(
                        self._log_main,
                        f"[red]{name} crashed (exit {exit_code})[/red]{reason}",
                    )
                except Exception:
                    pass

    # ── Log helpers ───────────────────────────────────────────

    def _log_main(self, text: str) -> None:
        try:
            _ = self.query_one("#log-main", BufferedRichLog).write(text)
        except Exception:
            pass

    def _write_service_log(self, name: str, text: str) -> None:
        try:
            _ = self.query_one(f"#log-{name}", BufferedRichLog).write(text)
        except Exception:
            pass

    def _summarize_crash_reason(self, name: str) -> str:
        """Return user-facing crash hint using recent service output."""
        try:
            widget = self.query_one(f"#log-{name}", BufferedRichLog)
            buf = widget.iter_buffer_lines()
        except Exception:
            return ""
        if not buf:
            return ""
        for line in buf:
            low = line.lower()
            if "port is already in use" in low or "address already in use" in low:
                return " [yellow](Port already in use)[/yellow]"
        for raw in reversed(buf):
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
        """Introspect Router registrations (blocking gRPC) in a worker thread."""
        registrations = introspect_registrations()
        if not registrations:
            return
        self.call_from_thread(self._apply_projects, registrations)

    def _apply_projects(self, registrations: list[IntrospectionProjectWire]) -> None:
        """Mount/update project cards (must run on the event loop)."""
        for proj in registrations:
            pid = proj.get("project_id", "")
            if not pid:
                continue
            if pid not in self._known_projects:
                self._known_projects.add(pid)
                card = ProjectCard(
                    render_project_content(pid, proj),
                    id=f"proj-{pid}",
                )
                _ = self.query_one("#projects-row", Horizontal).mount(card)
                self._log_main(f"[green]Project registered: {pid}[/green]")
            else:
                try:
                    self.query_one(f"#proj-{pid}", ProjectCard).update(
                        render_project_content(pid, proj),
                    )
                except Exception:
                    pass
