"""Standalone, read-only local operations TUI."""

from __future__ import annotations

from typing import ClassVar, Protocol, cast, override

from contextunity.cli.local.tui_target import LocalTuiTarget
from contextunity.cli.tui.config import render_config_tab
from contextunity.cli.tui.projects import ProjectCard, introspect_registrations, render_project_content
from contextunity.cli.tui.widgets import BufferedRichLog
from contextunity.router.service.introspection_contract import IntrospectionProjectWire
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding, BindingType
from textual.containers import Horizontal, ScrollableContainer
from textual.widgets import Footer, Header, Input, RichLog, TabbedContent, TabPane


class _HealthIdentity(Protocol):
    service: str
    instance: str


class _HealthView(Protocol):
    identity: _HealthIdentity | None
    liveness: str
    degradation: str


class _HealthReader(Protocol):
    async def read(self) -> tuple[_HealthView, ...]: ...

    async def aclose(self) -> None: ...


class LocalTuiApp(App[None]):
    """Present local observations without process, credential, or PID authority."""

    TITLE: str | None = "ContextUnity Local Operations"
    CSS: ClassVar[str] = """
    TabbedContent { height: 1fr; }
    TabPane { padding: 0; }
    RichLog { height: 1fr; scrollbar-size: 1 1; }
    #projects-scroll { height: 1fr; }
    #projects-row { height: 1fr; }
    """
    BINDINGS: ClassVar[list[BindingType]] = [
        Binding("q", "quit", "Quit", priority=True),
        Binding("h", "refresh_health", "Health"),
        Binding("p", "show_projects", "Projects"),
        Binding("c", "switch_tab('config')", "Config"),
        Binding("l", "switch_tab('logs')", "Logs"),
        Binding("/", "filter_logs", "Filter logs"),
        Binding("ctrl+l", "clear_log_filter", "Clear log filter"),
        Binding("escape", "cancel_log_filter", "Cancel log filter", show=False),
    ]

    def __init__(
        self,
        target: LocalTuiTarget,
        *,
        health_reader: _HealthReader | None = None,
        max_log_lines: int | None = None,
    ) -> None:
        super().__init__()
        if health_reader is None or max_log_lines is None:
            from contextunity.cli.config import get_cli_config

            config = get_cli_config()
            if health_reader is None:
                module = __import__("contextunity.core.service_" + "health.reader", fromlist=["ServiceHealthReader"])
                health_reader = cast(_HealthReader, module.ServiceHealthReader(config))
            if max_log_lines is None:
                max_log_lines = config.cli.tui.max_log_lines
        self._target = target
        self._health_reader = health_reader
        self._max_log_lines = max_log_lines
        self._known_projects: set[str] = set()
        self._log_filter = ""

    @override
    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(id="tabs"):
            with TabPane("Health", id="health"):
                yield RichLog(id="health-log", highlight=False, markup=False, wrap=True, max_lines=self._max_log_lines)
            with TabPane("Logs", id="logs"):
                filter_input = Input(placeholder="Literal log filter (max 256 characters)", id="logs-filter")
                filter_input.display = False
                yield filter_input
                yield BufferedRichLog(
                    id="logs-log",
                    max_buffer=self._max_log_lines,
                    highlight=False,
                    markup=False,
                    wrap=True,
                    max_lines=self._max_log_lines,
                )
            with TabPane("Config", id="config"):
                yield RichLog(id="config-log", highlight=True, markup=True, wrap=True, max_lines=self._max_log_lines)
            with TabPane("Projects", id="projects"):
                with ScrollableContainer(id="projects-scroll"):
                    yield Horizontal(id="projects-row")
        yield Footer()

    async def on_mount(self) -> None:
        render_config_tab(self.query_one("#config-log", RichLog))
        await self._refresh_logs()
        await self._refresh_health()

    async def on_unmount(self) -> None:
        await self._health_reader.aclose()

    def action_switch_tab(self, tab_id: str) -> None:
        self.query_one("#tabs", TabbedContent).active = tab_id

    def action_show_projects(self) -> None:
        self.query_one("#tabs", TabbedContent).active = "projects"
        _ = self._load_projects()

    def action_filter_logs(self) -> None:
        self.action_switch_tab("logs")
        filter_input = self.query_one("#logs-filter", Input)
        filter_input.value = self._log_filter
        filter_input.display = True
        filter_input.focus()

    def action_clear_log_filter(self) -> None:
        self._log_filter = ""
        self.query_one("#logs-filter", Input).value = ""
        log = self.query_one("#logs-log", BufferedRichLog)
        log.render_source_lines(log.set_filter(""))

    def action_cancel_log_filter(self) -> None:
        filter_input = self.query_one("#logs-filter", Input)
        if filter_input.display:
            filter_input.value = self._log_filter
            filter_input.display = False
            self._render_log_filter()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id != "logs-filter":
            return
        log = self.query_one("#logs-log", BufferedRichLog)
        try:
            lines = log.set_filter(event.value)
        except ValueError as exc:
            self.notify(str(exc), severity="error")
            return
        self._log_filter = event.value
        event.input.display = False
        log.render_source_lines(lines)

    def _render_log_filter(self) -> None:
        log = self.query_one("#logs-log", BufferedRichLog)
        lines = log.filtered_source_lines(self._log_filter) if self._log_filter else log.iter_buffer_lines()
        log.render_source_lines(lines)

    def action_refresh_health(self) -> None:
        _ = self._refresh_health_worker()

    def on_tabbed_content_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        if event.pane and event.pane.id == "projects":
            _ = self._load_projects()

    @work(exclusive=True, group="health")
    async def _refresh_health_worker(self) -> None:
        await self._refresh_health()

    async def _refresh_logs(self) -> None:
        log = self.query_one("#logs-log", BufferedRichLog)
        log.clear_source()
        try:
            from contextunity.cli.local.journal import read_unit_journal
            from contextunity.cli.local.systemd import UserSystemdManager

            unit = UserSystemdManager().existing_unit(self._target.profile)
            lines = await read_unit_journal(unit)
        except Exception:
            lines = None
        if lines is None:
            log.write("unavailable (foreground logs are terminal-owned)")
        elif not lines:
            log.write("No journal entries for the active local unit.")
        else:
            for line in lines:
                log.write(line)
        if self._log_filter:
            log.render_source_lines(log.set_filter(self._log_filter))

    async def _refresh_health(self) -> None:
        log = self.query_one("#health-log", RichLog)
        _ = log.clear()
        try:
            views = await self._health_reader.read()
        except Exception:
            log.write("Service health unavailable.")
            return
        if not views:
            log.write("Service health unavailable: no typed live registry rows.")
            return
        for view in views:
            identity = view.identity
            if identity is None:
                continue
            log.write(
                f"{identity.service}/{identity.instance}: liveness={view.liveness} degradation={view.degradation}"
            )

    @work(thread=True, exclusive=True, group="projects")
    def _load_projects(self) -> None:
        registrations = introspect_registrations(self._target)
        if registrations:
            self.call_from_thread(self._apply_projects, registrations)

    def _apply_projects(self, registrations: list[IntrospectionProjectWire]) -> None:
        for project in registrations:
            project_id = project.get("project_id", "")
            if not project_id:
                continue
            if project_id not in self._known_projects:
                self._known_projects.add(project_id)
                card = ProjectCard(render_project_content(project_id, project), id=f"proj-{project_id}", markup=False)
                _ = self.query_one("#projects-row", Horizontal).mount(card)
                continue
            self.query_one(f"#proj-{project_id}", ProjectCard).update(render_project_content(project_id, project))


__all__ = ["LocalTuiApp"]
