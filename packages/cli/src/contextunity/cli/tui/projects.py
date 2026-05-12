"""Project-card UI helpers for CLI TUI."""

from __future__ import annotations

from collections.abc import Mapping

from contextunity.cli.project_registry_schema import (
    GraphRegistration,
    ProjectRegistration,
    extract_project_registrations,
)
from contextunity.core import get_contextunit_logger
from textual.widgets import Static

logger = get_contextunit_logger(__name__)


def introspect_registrations() -> list[ProjectRegistration]:
    """Call IntrospectRegistrations on the local Router via gRPC."""
    import grpc
    from contextunity.core import router_pb2_grpc
    from contextunity.core.config import get_core_config
    from contextunity.core.contextunit_pb2 import ContextUnit
    from contextunity.core.permissions import Permissions
    from contextunity.core.signing import get_signing_backend
    from contextunity.core.token_utils import create_grpc_metadata_with_token
    from contextunity.core.tokens import mint_service_token
    from google.protobuf import struct_pb2

    config = get_core_config()
    router_url = config.router_url or "localhost:50050"

    token = mint_service_token(
        "tui-introspect",
        permissions=(Permissions.ROUTER_INTROSPECT,),
        allowed_tenants=("*",),
        ttl_s=60,
    )

    try:
        backend = get_signing_backend(project_id="tui-introspect")
        metadata = create_grpc_metadata_with_token(token, backend=backend)

        channel = grpc.insecure_channel(router_url)
        stub = router_pb2_grpc.RouterServiceStub(channel)

        payload = struct_pb2.Struct()
        unit = ContextUnit(payload=payload)

        response = stub.IntrospectRegistrations(unit, metadata=metadata, timeout=3)

        from google.protobuf.json_format import MessageToDict

        result_raw = MessageToDict(response.payload)
        channel.close()
        if not isinstance(result_raw, Mapping):
            return []
        return extract_project_registrations(result_raw)
    except grpc.RpcError as exc:
        logger.debug("TUI introspection RPC failed: %s", exc)
        return []
    except Exception as exc:
        logger.warning("TUI introspection setup failed: %s", exc)
        return []


class ProjectCard(Static):
    """Single project column in the Projects tab."""

    DEFAULT_CSS = """
    ProjectCard {
        width: 1fr;
        min-width: 40;
        max-width: 60;
        height: 1fr;
        border: solid $accent;
        padding: 1 2;
        margin: 0 1;
    }
    """


def _render_tools(lines: list[str], data: ProjectRegistration) -> None:
    tools = data.get("tools", [])
    if not tools:
        return
    lines.append("")
    lines.append("[bold]Tools[/bold]")
    for tool in tools:
        tname = tool.get("name", "?")
        ttype = tool.get("type", "?")
        lines.append(f"  • {tname} [dim]({ttype})[/dim]")


def _render_edges(lines: list[str], graph: GraphRegistration) -> None:
    edges = graph.get("edges", [])
    if not edges:
        return
    lines.append("")
    lines.append("  [dim]edges:[/dim]")
    for edge in edges:
        src = edge.get("from_", "?")
        tgt = edge.get("to")
        cond = edge.get("condition_key")
        if tgt:
            lines.append(f"    {src} [dim]→[/dim] {tgt}")
            continue
        if not cond:
            continue
        cmap = edge.get("condition_map", {})
        if not cmap:
            lines.append(f"    {src} [magenta]?{cond}[/magenta]: (empty)")
            continue

        items = list(cmap.items())
        first_k, first_v = items[0]
        prefix_text = f"    {src} ?{cond}: "
        indent = " " * len(prefix_text)
        lines.append(f"    {src} [magenta]?{cond}[/magenta]: {first_k} [dim]→[/dim] {first_v}")
        for key, value in items[1:]:
            lines.append(f"{indent}{key} [dim]→[/dim] {value}")


def _render_graphs(lines: list[str], data: ProjectRegistration) -> None:
    graphs = data.get("graphs", {})
    if not graphs:
        return
    lines.append("")
    lines.append("[bold]Graphs[/bold]")
    for gname, graph in graphs.items():
        is_default = graph.get("default", False)
        marker = " [green]★[/green]" if is_default or len(graphs) == 1 else ""
        source = graph.get("source", "inline")
        lines.append(f"  [cyan]{gname}[/cyan]{marker} [dim]({source})[/dim]")

        nodes = graph.get("nodes", [])
        for index, node in enumerate(nodes):
            if index > 0:
                lines.append("")
            nname = node.get("name", "?")
            ntype = node.get("type", "?")
            model = node.get("model", "")
            pii = " [yellow]🔒[/yellow]" if node.get("pii_masking") else ""
            tb = node.get("tool_binding", "")

            is_last = index == len(nodes) - 1
            icon = "■" if is_last else "↓"
            type_tag = f"[dim][{ntype}][/dim]"
            if model:
                lines.append(f"  {icon} {nname} {type_tag} [green]{model}[/green]{pii}")
            elif tb:
                binding = tb if isinstance(tb, str) else ", ".join(tb)
                lines.append(f"  {icon} {nname} {type_tag} [dim]→[/dim] [blue]{binding}[/blue]")
            else:
                lines.append(f"  {icon} {nname} {type_tag}{pii}")

        _render_edges(lines, graph)


def _render_policy(lines: list[str], data: ProjectRegistration) -> None:
    policy = data.get("policy", {})
    if not policy:
        return
    lines.append("")
    lines.append("[bold]Policy[/bold]")
    default_model = policy.get("default_ai_model")
    if default_model:
        lines.append(f"  default model: [green]{default_model}[/green]")
    fallbacks = policy.get("fallback_ai_models", [])
    if fallbacks:
        lines.append(f"  fallback models: [green]{', '.join(fallbacks)}[/green]")
    if "langfuse_tracing" in policy:
        tracing = policy["langfuse_tracing"]
        color = "green" if tracing else "dim"
        status = "on" if tracing else "off"
        lines.append(f"  langfuse tracing: [{color}]{status}[/{color}]")


def render_project_content(project_id: str, data: ProjectRegistration) -> str:
    """Render one project card body."""
    lines = [
        f"[bold]{project_id}[/bold]",
        "[dim]─[/dim]" * 36,
    ]

    services = data.get("services", {})
    if services:
        enabled = [name for name, service in services.items() if service.get("enabled")]
        if enabled:
            lines.append(f"[dim]services:[/dim] {', '.join(enabled)}")
    _render_tools(lines, data)
    _render_graphs(lines, data)
    _render_policy(lines, data)

    return "\n".join(lines)
