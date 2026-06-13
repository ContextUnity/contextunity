"""TUI package — Textual-based supervisor dashboard."""

from __future__ import annotations

from contextunity.cli.tui.app import SupervisorTUI


def run_tui(*, dev_mode: bool = False) -> None:
    SupervisorTUI(dev_mode=dev_mode).run()


__all__ = ["SupervisorTUI", "run_tui"]
