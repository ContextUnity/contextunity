"""Standalone TUI read-only ownership contracts."""

from __future__ import annotations

import asyncio

from contextunity.cli.local.tui_target import LocalTuiTarget
from contextunity.cli.tui.app import LocalTuiApp
from contextunity.cli.tui.widgets import BufferedRichLog
from contextunity.core.permissions import Permissions
from contextunity.core.tokens import ContextToken, PlatformBound
from textual.widgets import Input
from typer.testing import CliRunner


class _Reader:
    def __init__(self) -> None:
        self.closed = 0

    async def aclose(self) -> None:
        self.closed += 1


def _target() -> LocalTuiTarget:
    return LocalTuiTarget(
        profile="local",
        router_url="localhost:50050",
        token=ContextToken(
            token_id="local-operator",
            project_binding=PlatformBound(),
            permissions=(Permissions.ADMIN_ALL, Permissions.ROUTER_INTROSPECT),
            exp_unix=9_999_999_999.0,
        ),
    )


def test_connect_and_disconnect_never_own_service_lifecycle() -> None:
    reader = _Reader()
    app = LocalTuiApp(_target(), health_reader=reader)

    asyncio.run(app.on_unmount())

    assert not hasattr(app, "_svc")
    assert not hasattr(app, "action_restart_all")
    assert reader.closed == 1


def test_tui_command_resolves_target_before_launch(monkeypatch) -> None:
    from contextunity.cli import main
    from contextunity.cli import tui as tui_package
    from contextunity.cli.local import tui_target

    target = _target()
    calls: dict[str, object] = {}

    class _Resolver:
        def resolve(self, *, profile: str | None, endpoint: str | None) -> LocalTuiTarget:
            calls["profile"] = profile
            calls["endpoint"] = endpoint
            return target

    monkeypatch.setattr(tui_target, "LocalTuiTargetResolver", _Resolver)
    monkeypatch.setattr(tui_package, "run_tui", lambda value: calls.update(target=value))

    result = CliRunner().invoke(main.app, ["tui", "--profile", "local", "--endpoint", "localhost:50050"])

    assert result.exit_code == 0, result.stdout
    assert calls == {"profile": "local", "endpoint": "localhost:50050", "target": target}


def test_slash_filter_is_display_only_and_never_refreshes_journal(monkeypatch) -> None:
    reader = _Reader()
    app = LocalTuiApp(_target(), health_reader=reader, max_log_lines=10)
    refreshes = 0

    async def no_journal_refresh() -> None:
        nonlocal refreshes
        refreshes += 1

    monkeypatch.setattr(app, "_refresh_logs", no_journal_refresh)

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
            assert log.iter_buffer_lines() == ("literal.* source row",)
            await pilot.press("ctrl+l")
            assert log.iter_buffer_lines() == ("literal.* source row",)

    asyncio.run(exercise())
    assert refreshes == 1
