"""Standalone read-only Textual operations client."""

from __future__ import annotations

from contextunity.cli.local.tui_target import LocalTuiTarget
from contextunity.cli.tui.app import LocalTuiApp


def run_tui(target: LocalTuiTarget) -> None:
    """Run the TUI after the CLI has resolved its only allowed target."""
    LocalTuiApp(target).run()


__all__ = ["LocalTuiApp", "run_tui"]
