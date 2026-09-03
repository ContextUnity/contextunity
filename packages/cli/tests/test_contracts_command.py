"""Public CLI contracts export formats and bounded rendering."""

from __future__ import annotations

import json
from pathlib import Path

from contextunity.core.narrowing import as_json_dict_list
from typer.testing import CliRunner


def _invoke(arguments: list[str]):
    from contextunity.cli.main import app

    return CliRunner().invoke(app, arguments, terminal_width=1000)


def test_contracts_terminal_projection_is_bounded() -> None:
    result = _invoke(["contracts"])

    assert result.exit_code == 0, result.output
    assert "CLI Command Contracts" in result.output
    assert "contextunity" in result.output
    assert len(result.output) < 100_000


def test_contracts_json_is_structurally_valid_and_bounded() -> None:
    result = _invoke(["contracts", "--json"])

    assert result.exit_code == 0, result.output
    payload = as_json_dict_list(json.loads(result.output))
    assert payload
    assert {"command", "capability", "service_owner", "api_path", "output_modes", "phase"} <= payload[0].keys()
    assert len(result.output) < 100_000


def test_contracts_markdown_output_file_uses_registry_renderer(tmp_path: Path) -> None:
    output_path = tmp_path / "contracts.md"
    result = _invoke(["contracts", "--out", str(output_path)])

    assert result.exit_code == 0, result.output
    rendered = output_path.read_text(encoding="utf-8")
    assert rendered.startswith("| Command | Capability | Owner | API Path |")
    assert "contextunity" in rendered
    assert len(rendered) < 100_000


def test_contracts_json_output_file_is_machine_readable(tmp_path: Path) -> None:
    output_path = tmp_path / "contracts.json"
    result = _invoke(["contracts", "--out", str(output_path), "--format", "json"])

    assert result.exit_code == 0, result.output
    payload = as_json_dict_list(json.loads(output_path.read_text(encoding="utf-8")))
    assert payload
    command = payload[0]["command"]
    assert isinstance(command, str) and command.startswith("contextunity")


def test_contracts_invalid_format_rejects_without_file_write(tmp_path: Path) -> None:
    output_path = tmp_path / "missing" / "contracts.invalid"
    result = _invoke(["contracts", "--out", str(output_path), "--format", "xml"])

    assert result.exit_code == 1
    assert "Invalid --format" in result.output
    assert not output_path.parent.exists()
    assert not output_path.exists()
