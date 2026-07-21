"""Legacy process-owning TUI command routes remain removed."""

from typer.testing import CliRunner


def test_legacy_tui_flags_are_rejected_before_local_lifecycle() -> None:
    from contextunity.cli import main

    runner = CliRunner()

    top_level = runner.invoke(main.app, ["up", "--tui"])
    local = runner.invoke(main.app, ["local", "up", "--tui"])

    assert top_level.exit_code != 0
    assert local.exit_code != 0
    assert "--tui" in top_level.output
    assert "--tui" in local.output
