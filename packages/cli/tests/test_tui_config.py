"""TUI configuration redaction contracts."""

from __future__ import annotations

from pathlib import Path
from typing import Self

import pytest
from contextunity.cli.config import reset_cli_config
from contextunity.cli.tui.config import render_config_tab
from contextunity.core.config import reset_core_config
from rich.console import RenderableType
from textual.widgets import RichLog


class _RecordingRichLog(RichLog):
    def __init__(self) -> None:
        super().__init__(highlight=True, markup=True, wrap=True, max_lines=10)
        self.messages: list[str] = []

    def write(
        self,
        content: RenderableType | object,
        width: int | None = None,
        expand: bool = False,
        shrink: bool = True,
        scroll_end: bool | None = None,
        animate: bool = False,
    ) -> Self:
        self.messages.append(str(content))
        return self


def test_config_tab_redacts_secrets_and_escapes_discovered_file_markup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "super-secret"
    marked_config = tmp_path / "[bold]token=super-secret.yml"
    marked_config.write_text("cli: {}\n", encoding="utf-8")
    (tmp_path / "[bold].yml").write_text("cli: {}\n", encoding="utf-8")
    monkeypatch.setenv("CU_CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("CU_PLATFORM_SECRET", secret)
    reset_core_config()
    reset_cli_config()
    log = _RecordingRichLog()
    render_config_tab(log)
    rendered = "\n".join(log.messages)

    assert secret not in rendered
    assert "[redacted]" in rendered
    assert r"\[bold]" in rendered
    assert "Config Summary" in rendered
    assert "config_file" in rendered
    assert len(rendered) <= 250


def test_config_tab_pairs_discovered_system_file_with_its_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    empty_fallback_dir = tmp_path / "fallback"
    system_config_dir = tmp_path / "system"
    monkeypatch.chdir(tmp_path)
    empty_fallback_dir.mkdir()
    system_config_dir.mkdir()
    config_file = system_config_dir / "later.yml"
    config_file.write_text("cli: {}\n", encoding="utf-8")
    monkeypatch.delenv("CU_CONFIG_DIR", raising=False)
    monkeypatch.setenv("CU_CONTEXTUNITY_CONFIG_FILE", str(config_file))
    monkeypatch.setattr("contextunity.cli.config.CLI_FALLBACK_DIRS", lambda: [empty_fallback_dir])
    monkeypatch.setattr("contextunity.core.config.loader.SYSTEM_CONFIG_DIR", system_config_dir)
    reset_core_config()
    reset_cli_config()

    log = _RecordingRichLog()
    render_config_tab(log)
    rendered = "\n".join(log.messages)

    assert f"config_dir = {system_config_dir}" in rendered
    assert f"config_file = {config_file.name}" in rendered
    assert str(empty_fallback_dir) not in rendered
