"""Universal Django management command for federated tool discovery, invocation, and MCP serving."""

from __future__ import annotations

import json
import sys
from typing import override
from uuid import uuid4

from contextunity.core.operator_credentials import is_loopback_host
from contextunity.core.sdk.streaming.bidi import FederatedToolCallContext
from contextunity.django.tools.cli import format_envelope_table, load_json_arguments, render_ascii_table
from contextunity.django.tools.dispatcher import ToolDispatcher
from contextunity.django.tools.mcp_server import McpJsonRpcServer
from contextunity.django.tools.registry import ToolRegistry
from pydantic import ValidationError

from django.core.management.base import BaseCommand, CommandError, CommandParser


def _build_registry() -> ToolRegistry:
    try:
        return ToolRegistry.from_django_settings()
    except ValueError as exc:
        raise CommandError(str(exc)) from exc


def _as_optional_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _as_str(value: object, default: str = "") -> str:
    return value if isinstance(value, str) else default


class Command(BaseCommand):
    """List, inspect, invoke, or serve registered ContextUnity federated tools."""

    help = "Discover, inspect, call, or serve ContextUnity FederatedToolkit tools."

    @override
    def add_arguments(self, parser: CommandParser) -> None:
        subparsers = parser.add_subparsers(dest="action", required=True)

        list_p = subparsers.add_parser("list", help="List registered tools.")
        _ = list_p.add_argument("--toolkit", default=None, help="Filter by toolkit class name.")
        _ = list_p.add_argument("--format", dest="output_format", choices=("json", "table"), default="table")
        _ = list_p.add_argument("--json", dest="as_json", action="store_true", help="Alias for --format json.")

        schema_p = subparsers.add_parser("schema", help="Print JSON Schema for a tool.")
        _ = schema_p.add_argument("tool_name", help="Registered tool name.")

        call_p = subparsers.add_parser("call", help="Invoke a registered tool.")
        _ = call_p.add_argument("tool_name", help="Registered tool name.")
        input_group = call_p.add_mutually_exclusive_group()
        _ = input_group.add_argument(
            "--json", dest="json_text", default=None, help="JSON object args or '-' for stdin."
        )
        _ = input_group.add_argument("--file", dest="file_path", default=None, help="Path to JSON object args file.")
        _ = call_p.add_argument("--format", dest="output_format", choices=("json", "table"), default="json")
        _ = call_p.add_argument("--tenant", default="", help="Caller tenant / project identifier.")
        _ = call_p.add_argument("--user", default="", help="Caller user identifier.")

        mcp_p = subparsers.add_parser("mcp", help="Run the zero-dependency MCP JSON-RPC 2.0 server.")
        _ = mcp_p.add_argument("--transport", choices=("stdio", "http"), default="stdio")
        _ = mcp_p.add_argument("--host", default="127.0.0.1")
        _ = mcp_p.add_argument("--port", type=int, default=8765)
        _ = mcp_p.add_argument("--mount-path", default="/mcp")
        _ = mcp_p.add_argument("--tenant", default="")
        _ = mcp_p.add_argument("--user", default="")
        _ = mcp_p.add_argument("--no-auth", action="store_true", help="Disable HTTP auth (loopback --host only).")

    @override
    def handle(self, *args: object, **options: object) -> None:
        _ = args
        action = _as_str(options.get("action"))
        registry = _build_registry()
        if action == "list":
            self._handle_list(registry, options)
        elif action == "schema":
            self._handle_schema(registry, _as_str(options.get("tool_name")))
        elif action == "call":
            self._handle_call(registry, options)
        elif action == "mcp":
            self._handle_mcp(registry, options)
        else:
            raise CommandError(f"Unknown action: {action!r}")

    def _handle_list(self, registry: ToolRegistry, options: dict[str, object]) -> None:
        specs = registry.list_specs(toolkit=_as_optional_str(options.get("toolkit")))
        rows: list[dict[str, object]] = [
            {
                "name": spec.name,
                "toolkit": spec.toolkit,
                "summary": spec.summary,
                "parameters": list(spec.parameters),
            }
            for spec in specs
        ]
        output_format = "json" if options.get("as_json") is True else _as_str(options.get("output_format"), "table")
        if output_format == "json":
            _ = self.stdout.write(json.dumps(rows, ensure_ascii=False, indent=2, allow_nan=False))
        else:
            _ = self.stdout.write(render_ascii_table(rows, columns=("name", "toolkit", "summary")))

    def _handle_schema(self, registry: ToolRegistry, tool_name: str) -> None:
        try:
            spec = registry.get_spec(tool_name)
        except KeyError as exc:
            raise CommandError(str(exc)) from exc
        payload: dict[str, object] = {
            "name": spec.name,
            "toolkit": spec.toolkit,
            "summary": spec.summary,
            "description": spec.description,
            "parameters": list(spec.parameters),
            "inputSchema": spec.input_schema,
        }
        _ = self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False))

    def _handle_call(self, registry: ToolRegistry, options: dict[str, object]) -> None:
        tool_name = _as_str(options.get("tool_name"))
        tenant = _as_str(options.get("tenant"))
        user = _as_str(options.get("user"))
        output_format = _as_str(options.get("output_format"), "json")
        try:
            arguments = load_json_arguments(
                json_text=_as_optional_str(options.get("json_text")),
                file_path=_as_optional_str(options.get("file_path")),
            )
            context = FederatedToolCallContext(
                project_id=tenant,
                tool_name=tool_name,
                request_id=f"cli:{uuid4()}",
                caller_tenant=tenant,
                user_id=user,
            )
            outcome = ToolDispatcher(registry).invoke_outcome_sync(tool_name, context=context, arguments=arguments)
            rendered = (
                format_envelope_table(outcome.to_dict()) if output_format == "table" else outcome.dump_json(indent=2)
            )
        except (KeyError, ValidationError, ValueError, OSError, json.JSONDecodeError, TypeError) as exc:
            raise CommandError(str(exc)) from exc
        _ = self.stdout.write(rendered)
        if not outcome.ok:
            raise CommandError(f"Tool {tool_name!r} returned ok=False")

    def _handle_mcp(self, registry: ToolRegistry, options: dict[str, object]) -> None:
        tenant = _as_str(options.get("tenant"))
        user = _as_str(options.get("user"))
        transport = _as_str(options.get("transport"), "stdio")
        try:
            server = McpJsonRpcServer(registry, tenant=tenant, user_id=user)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if transport == "stdio":
            server.serve_stdio(stdin=sys.stdin, stdout=sys.stdout)
            return
        host = _as_str(options.get("host"), "127.0.0.1")
        raw_port = options.get("port")
        port = raw_port if isinstance(raw_port, int) else 8765
        mount_path = _as_str(options.get("mount_path"), "/mcp")
        require_auth = options.get("no_auth") is not True
        if not require_auth and not is_loopback_host(host):
            raise CommandError(f"--no-auth requires a loopback --host, got {host!r}.")
        httpd = server.make_http_server(host, port, require_auth=require_auth, mount_path=mount_path)
        _ = self.stderr.write(f"Serving MCP HTTP on http://{host}:{port}{mount_path}\n")
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            _ = self.stderr.write("Stopping MCP HTTP server.\n")
        finally:
            httpd.server_close()
