"""Standalone TUI read-only ownership contracts."""

from __future__ import annotations

import asyncio
from typing import override

import pytest
from contextunity.cli.config import CliConfig
from contextunity.cli.local.tui_target import LocalTuiTarget
from contextunity.cli.tui.app import LocalTuiApp
from contextunity.cli.tui.widgets import BufferedRichLog
from contextunity.core.config import SharedConfig
from contextunity.core.permissions import Permissions
from contextunity.core.service_health.models import ServiceHealthTarget, ServiceHealthView, ServiceLivenessState
from contextunity.core.service_health.reader import ServiceHealthReader
from contextunity.core.tokens import ContextToken, PlatformBound
from textual.widgets import Input, RichLog
from typer.testing import CliRunner


class ObservingHealthReader(ServiceHealthReader):
    def __init__(self, config: SharedConfig) -> None:
        super().__init__(config)
        self.events: list[str] = []

    @override
    async def read(self) -> tuple[ServiceHealthView, ...]:
        self.events.append("read")
        return ()

    @override
    async def probe_endpoint(self, endpoint: str, target: ServiceHealthTarget) -> ServiceLivenessState:
        self.events.append(f"probe:{endpoint}")
        return "serving" if target.transport == "grpc" else "unreachable"

    async def aclose(self) -> None:
        self.events.append("close")
        await super().aclose()


class _Resolver:
    def __init__(self, target: LocalTuiTarget, events: list[str]) -> None:
        self._target = target
        self._events = events

    def resolve(self, *, profile: str | None, endpoint: str | None) -> LocalTuiTarget:
        self._events.extend((f"resolve:{profile}", f"endpoint:{endpoint}"))
        return self._target


class _JournalManager:
    def existing_unit(self, profile: str) -> object:
        return object()


def _target() -> LocalTuiTarget:
    return LocalTuiTarget(
        profile="local",
        router_url="localhost:50050",
        bearer="stored.local.bearer",
        token=ContextToken(
            token_id="local-operator",
            project_binding=PlatformBound(),
            permissions=(Permissions.ADMIN_ALL, Permissions.ROUTER_INTROSPECT),
            exp_unix=9_999_999_999.0,
        ),
    )


@pytest.mark.parametrize(
    ("redis", "observed", "panel"),
    [
        pytest.param(
            {"enabled": True, "url": "redis://registry:6379"},
            ["read"],
            ["Service health unavailable: no typed live registry rows."],
            id="registry-configured",
        ),
        pytest.param(
            {"enabled": False},
            [
                "probe:operator:s3cr3t-pw@brain.local:1?token=t0ken-q",
                "probe:router.local:2",
                "probe:worker.local:3",
                "probe:127.0.0.1:4",
            ],
            [
                "brain ***@brain.local:1?***: liveness=serving degradation=unknown (direct probe, registry not configured)",
                "router router.local:2: liveness=serving degradation=unknown (direct probe, registry not configured)",
                "worker worker.local:3: liveness=serving degradation=unknown (direct probe, registry not configured)",
                "forge 127.0.0.1:4: liveness=unreachable degradation=unknown (direct probe, registry not configured)",
            ],
            id="local-stack-without-registry",
        ),
    ],
)
def test_mount_reads_the_shared_health_source_and_unmount_closes_the_injected_reader(
    redis: dict[str, object], observed: list[str], panel: list[str]
) -> None:
    config = CliConfig.model_validate(
        {
            "redis": redis,
            "brain_url": "operator:s3cr3t-pw@brain.local:1?token=t0ken-q",
            "router_url": "router.local:2",
            "worker_url": "worker.local:3",
            "forge": {"http_port": 4},
        }
    )
    reader = ObservingHealthReader(config)
    app = LocalTuiApp(_target(), health_reader=reader, max_log_lines=10, config=config)
    rendered: list[str] = []

    async def exercise() -> None:
        async with app.run_test():
            assert reader.events == observed
            rendered.extend(line.text for line in app.query_one("#health-log", RichLog).lines)

    asyncio.run(exercise())

    # The panel wraps at spaces and keeps them, so joined segments equal the written rows.
    assert "".join(rendered) == "".join(panel)
    assert "s3cr3t-pw" not in "".join(rendered) and "t0ken-q" not in "".join(rendered)
    assert reader.events == [*observed, "close"]


def test_tui_command_resolves_target_before_launch(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextunity.cli import main

    target = _target()
    events: list[str] = []
    launched: list[LocalTuiTarget] = []

    def resolve_target() -> _Resolver:
        return _Resolver(target, events)

    def launch_tui(value: LocalTuiTarget) -> None:
        events.append("launch")
        launched.append(value)

    monkeypatch.setattr("contextunity.cli.local.tui_target.LocalTuiTargetResolver", resolve_target)
    monkeypatch.setattr("contextunity.cli.tui.run_tui", launch_tui)

    result = CliRunner().invoke(main.app, ["tui", "--profile", "local", "--endpoint", "localhost:50050"])

    assert result.exit_code == 0, result.stdout
    assert events == ["resolve:local", "endpoint:localhost:50050", "launch"]
    assert launched == [target]


def test_slash_filter_is_display_only_and_never_refreshes_journal(monkeypatch: pytest.MonkeyPatch) -> None:
    app = LocalTuiApp(_target(), health_reader=ObservingHealthReader(SharedConfig()), max_log_lines=10)
    journal_reads: list[object] = []

    async def read_journal(unit: object) -> list[str]:
        journal_reads.append(unit)
        return ["startup journal row"]

    monkeypatch.setattr("contextunity.cli.local.systemd.UserSystemdManager", _JournalManager)
    monkeypatch.setattr("contextunity.cli.local.journal.read_unit_journal", read_journal)

    async def exercise() -> None:
        async with app.run_test() as pilot:
            log = app.query_one("#logs-log", BufferedRichLog)
            log.write("literal.* source row")
            await pilot.press("/")
            filter_input = app.query_one("#logs-filter", Input)
            assert filter_input.display
            filter_input.value = "literal.*"
            await pilot.press("enter")
            assert not filter_input.display
            assert log.iter_buffer_lines() == ("startup journal row", "literal.* source row")
            await pilot.press("ctrl+l")
            assert log.iter_buffer_lines() == ("startup journal row", "literal.* source row")

    asyncio.run(exercise())
    assert len(journal_reads) == 1
