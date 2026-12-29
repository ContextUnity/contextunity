"""Seam tests for contextunity.django.tools CLI helpers, cu_tools command, and host CLI factory."""

from __future__ import annotations

import io
import json
from pathlib import Path
from unittest.mock import patch

import django
import pytest
from contextunity.core.narrowing import object_attr
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.core.sdk.toolkit import FederatedToolkit, tool
from contextunity.django.tools.cli import (
    format_envelope_table,
    load_json_arguments,
    render_ascii_table,
    run_django_tools_cli,
)
from django.apps import apps as django_apps
from django.conf import settings as django_settings
from django.core.management import CommandError, call_command
from django.test import override_settings

if not django_settings.configured:
    django_settings.configure(SECRET_KEY="test-secret-key", INSTALLED_APPS=["contextunity.django"])
if not django_apps.ready:
    django.setup()

_TOOLKIT_PATH = f"{__name__}.CliTestToolkit"


class CliTestToolkit(FederatedToolkit):
    @tool("cli_echo")
    def echo(
        self,
        message: str,
        *,
        fail: bool = False,
        ctx: FederatedToolCallContext | None = None,
    ) -> dict[str, object]:
        """Echo message with caller context."""
        if fail:
            return {"ok": False, "error": f"forced failure: {message}"}
        return {
            "ok": True,
            "rows": [
                {
                    "message": message,
                    "tenant": object_attr(self.ctx, "caller_tenant") or "",
                    "user": object_attr(self.ctx, "user_id") or "",
                }
            ],
        }


def test_render_ascii_table_and_envelope_matrix() -> None:
    assert render_ascii_table([]) == "(no rows)"
    table = render_ascii_table([{"name": "cli_echo", "count": 2}])
    assert "name" in table and "cli_echo" in table and "-+-" in table
    assert format_envelope_table({"ok": True, "rows": []}) == "(no rows)"
    assert format_envelope_table({"ok": False, "error": "boom"}) == "ERROR: boom"
    assert "cli_echo" in format_envelope_table({"ok": True, "items": [{"tool": "cli_echo"}]})
    assert "42" in format_envelope_table({"ok": True, "data": {"answer": 42}})


def test_load_json_arguments_matrix(tmp_path: Path) -> None:
    assert load_json_arguments() == {}
    assert load_json_arguments(json_text='{"a": 1}') == {"a": 1}
    assert load_json_arguments(json_text="-", stdin=io.StringIO('{"b": 2}')) == {"b": 2}
    payload = tmp_path / "args.json"
    _ = payload.write_text('{"c": 3}', encoding="utf-8")
    assert load_json_arguments(file_path=str(payload)) == {"c": 3}

    with pytest.raises(ValueError, match="at most one"):
        _ = load_json_arguments(json_text="{}", file_path=str(payload))
    with pytest.raises(ValueError, match="JSON object"):
        _ = load_json_arguments(json_text="[1, 2]")
    with pytest.raises(json.JSONDecodeError):
        _ = load_json_arguments(json_text="{bad")


@pytest.mark.parametrize("flags", [("--format", "json"), ("--json",)])
def test_cu_tools_list_and_schema(flags: tuple[str, ...]) -> None:
    out = io.StringIO()
    with override_settings(CONTEXTUNITY_TOOLKITS=[_TOOLKIT_PATH], CONTEXTUNITY_EXCLUDED_TOOLKITS=[]):
        call_command("cu_tools", "list", *flags, stdout=out)
        data = json.loads(out.getvalue())
        assert isinstance(data, list) and data[0]["name"] == "cli_echo"

        table_out = io.StringIO()
        call_command("cu_tools", "list", "--format", "table", "--toolkit", "MissingToolkit", stdout=table_out)
        assert table_out.getvalue().strip() == "(no rows)"

        schema_out = io.StringIO()
        call_command("cu_tools", "schema", "cli_echo", stdout=schema_out)
        schema = json.loads(schema_out.getvalue())
        assert schema["name"] == "cli_echo" and "inputSchema" in schema

        with pytest.raises(CommandError, match="Unknown tool"):
            call_command("cu_tools", "schema", "missing_tool")


def test_cu_tools_call_json_table_file_and_error(tmp_path: Path) -> None:
    payload = tmp_path / "call.json"
    _ = payload.write_text(json.dumps({"message": "from-file"}), encoding="utf-8")
    with override_settings(CONTEXTUNITY_TOOLKITS=[_TOOLKIT_PATH], CONTEXTUNITY_EXCLUDED_TOOLKITS=[]):
        out = io.StringIO()
        call_command(
            "cu_tools",
            "call",
            "cli_echo",
            "--json",
            '{"message": "hi"}',
            "--tenant",
            "t1",
            "--user",
            "u1",
            stdout=out,
        )
        parsed = json.loads(out.getvalue())
        assert parsed["ok"] is True
        assert parsed["rows"][0] == {"message": "hi", "tenant": "t1", "user": "u1"}

        table_out = io.StringIO()
        call_command("cu_tools", "call", "cli_echo", "--file", str(payload), "--format", "table", stdout=table_out)
        assert "from-file" in table_out.getvalue()

        err_out = io.StringIO()
        with pytest.raises(CommandError, match="ok=False"):
            call_command(
                "cu_tools",
                "call",
                "cli_echo",
                "--json",
                '{"message": "nope", "fail": true}',
                stdout=err_out,
            )
        assert json.loads(err_out.getvalue())["ok"] is False

        with pytest.raises(CommandError, match="JSON object"):
            call_command("cu_tools", "call", "cli_echo", "--json", "[1]")

        stdin_out = io.StringIO()
        with patch("sys.stdin", io.StringIO('{"message": "from-stdin"}')):
            call_command("cu_tools", "call", "cli_echo", "--json", "-", stdout=stdin_out)
        assert json.loads(stdin_out.getvalue())["rows"][0]["message"] == "from-stdin"


def test_cu_tools_mcp_stdio() -> None:
    req = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n"
    fake_out = io.StringIO()
    with (
        override_settings(CONTEXTUNITY_TOOLKITS=[_TOOLKIT_PATH], CONTEXTUNITY_EXCLUDED_TOOLKITS=[]),
        patch("contextunity.django.management.commands.cu_tools.sys.stdin", io.StringIO(req)),
        patch("contextunity.django.management.commands.cu_tools.sys.stdout", fake_out),
    ):
        call_command("cu_tools", "mcp", "--transport", "stdio", "--tenant", "t1", "--user", "u1")
    resp = json.loads(fake_out.getvalue())
    assert resp["result"]["tools"][0]["name"] == "cli_echo"


@pytest.mark.parametrize(("flags", "expected_auth"), [((), True), (("--no-auth",), False)])
def test_cu_tools_mcp_http_auth_default(flags: tuple[str, ...], expected_auth: bool) -> None:
    err_out = io.StringIO()
    with (
        override_settings(CONTEXTUNITY_TOOLKITS=[_TOOLKIT_PATH], CONTEXTUNITY_EXCLUDED_TOOLKITS=[]),
        patch("contextunity.django.management.commands.cu_tools.McpJsonRpcServer.make_http_server") as mock_make,
    ):
        call_command("cu_tools", "mcp", "--transport", "http", *flags, stderr=err_out)
    mock_make.assert_called_once()
    assert mock_make.call_args.kwargs["require_auth"] is expected_auth
    mock_make.return_value.serve_forever.assert_called_once()
    mock_make.return_value.server_close.assert_called_once()


def test_run_django_tools_cli_bootstrap_and_routing() -> None:
    stderr = io.StringIO()
    with (
        patch("contextunity.django.tools.cli.django_apps.ready", False),
        patch("contextunity.django.tools.cli.get_env", return_value=""),
    ):
        code = run_django_tools_cli(["list"], prog="erp-cli", stderr=stderr)
    assert code == 2 and "DJANGO_SETTINGS_MODULE" in stderr.getvalue()

    help_out = io.StringIO()
    assert run_django_tools_cli(["--help"], prog="erp-cli", extra_subcommands={"sync": ("erp_sync",)}, stdout=help_out) == 0
    assert "sync" in help_out.getvalue()

    unknown_err = io.StringIO()
    assert run_django_tools_cli(["bogus"], prog="erp-cli", stderr=unknown_err) == 2
    assert "unknown subcommand" in unknown_err.getvalue()

    with patch("contextunity.django.tools.cli.call_command") as mock_call:
        code = run_django_tools_cli(
            ["sync", "--dry-run"],
            prog="erp-cli",
            extra_subcommands={"sync": ("erp_sync", "--all")},
        )
    assert code == 0
    mock_call.assert_called_once()
    assert mock_call.call_args.args == ("erp_sync", "--all", "--dry-run")

    stdout = io.StringIO()
    with override_settings(CONTEXTUNITY_TOOLKITS=[_TOOLKIT_PATH], CONTEXTUNITY_EXCLUDED_TOOLKITS=[]):
        assert run_django_tools_cli(["list", "--json"], prog="erp-cli", stdout=stdout) == 0
    assert json.loads(stdout.getvalue())[0]["name"] == "cli_echo"
