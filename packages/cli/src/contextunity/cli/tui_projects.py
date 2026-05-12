"""Project-card UI helpers for CLI TUI."""

from __future__ import annotations

from contextunity.cli.project_registry_schema import GraphRegistration, ProjectRegistration
from textual.widgets import Static


class ProjectCard(Static):
    """Single project column in the Projects tab."""

    DEFAULT_CSS = """
    ProjectCard {
        width: 50;
        min-width: 50;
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
