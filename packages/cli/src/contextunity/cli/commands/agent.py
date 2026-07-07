"""contextunity agent — run and inspect agent executions.

``run`` dispatches through ContextRouter (never Worker directly); ``traces``
reads execution history back through ContextBrain's admin observability RPCs.
"""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.core.narrowing import as_json_dict_list
from contextunity.core.types import ContextUnitPayload
from rich.console import Console
from rich.table import Table

agent_app = typer.Typer(
    name="agent",
    help="Agent execution commands (ContextRouter + ContextBrain via SDK).",
    no_args_is_help=True,
)
console = Console()


def _client(profile: str, tenant: str | None, url: str | None, token: str | None) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@agent_app.command("run")
def agent_run(
    graph: Annotated[str, typer.Argument(help="Registered graph/agent name, e.g. 'coder'.")],
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    input_text: Annotated[str | None, typer.Option("--input")] = None,
    profile: Annotated[str, typer.Option("--profile")] = "default",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Execute a registered agent graph through ContextRouter."""
    asyncio.run(_agent_run_impl(graph, tenant, input_text, profile, url, token, as_json))


async def _agent_run_impl(
    graph: str,
    tenant: str | None,
    input_text: str | None,
    profile: str,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    router = client.router()
    try:
        payload: ContextUnitPayload | None = {"input": input_text} if input_text is not None else None
        result = await router.execute_agent(graph, payload)
    finally:
        await router.close()

    if as_json:
        console.print(json.dumps(dict(result), indent=2, default=str), soft_wrap=True)
        return

    console.print(f"Graph: {graph}")
    output = result.get("final_output") or result.get("response") or result
    console.print(json.dumps(output, indent=2, default=str), soft_wrap=True)


@agent_app.command("traces")
def agent_traces(
    profile: Annotated[str, typer.Option("--profile")] = "default",
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    agent_id: Annotated[str | None, typer.Option("--agent-id")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    hours: Annotated[int, typer.Option("--hours")] = 24,
    limit: Annotated[int, typer.Option("--limit")] = 50,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search agent execution traces through ContextBrain admin observability."""
    asyncio.run(_agent_traces_impl(profile, tenant, agent_id, url, token, hours, limit, as_json))


async def _agent_traces_impl(
    profile: str,
    tenant: str | None,
    agent_id: str | None,
    url: str | None,
    token: str | None,
    hours: int,
    limit: int,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        payload = dict(await brain.admin_search_traces(tenant_id=tenant, agent_id=agent_id, hours=hours, limit=limit))
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps(payload, indent=2, default=str), soft_wrap=True)
        return

    traces = as_json_dict_list(payload.get("traces"))
    table = Table(title="Agent Traces")
    table.add_column("Trace ID", style="cyan")
    table.add_column("Agent", style="magenta")
    table.add_column("Status", style="green")
    for trace in traces:
        table.add_row(
            str(trace.get("trace_id", "—")),
            str(trace.get("agent_id", "—")),
            str(trace.get("status", "—")),
        )
    console.print(table)


__all__ = ["agent_app"]
