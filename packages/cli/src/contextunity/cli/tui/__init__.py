"""TUI package — Textual-based supervisor dashboard."""

from __future__ import annotations

from contextunity.cli.tui.app import SupervisorTUI


def run_tui(*, reload: bool = False) -> None:
    SupervisorTUI(reload=reload).run()


__all__ = ["SupervisorTUI", "run_tui"]
