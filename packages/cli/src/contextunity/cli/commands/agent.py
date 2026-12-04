"""contextunity agent — run and inspect agent executions.

``run`` dispatches through ContextRouter (never Worker directly); ``traces``
reads execution history back through ContextBrain's admin observability RPCs.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import Annotated
from uuid import UUID

import typer
from contextunity.cli.client import CLIClient
from contextunity.core.types import ContextUnitPayload
from rich.console import Console
from rich.table import Table

agent_app = typer.Typer(
    name="agent",
    help="Agent execution commands (ContextRouter + ContextBrain via SDK).",
    no_args_is_help=True,
)
console = Console()


def _client(profile: str | None, tenant: str | None, url: str | None, token: str | None) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@agent_app.command("run")
def agent_run(
    graph: Annotated[str, typer.Argument(help="Registered graph id, e.g. 'my_project:coder'.")],
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    input_text: Annotated[str | None, typer.Option("--input")] = None,
    profile: Annotated[str | None, typer.Option("--profile")] = None,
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
    profile: str | None,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    from contextunity.core.exceptions import ConfigurationError, SecurityError
    from contextunity.core.tokens import PlatformBound

    client = CLIClient(profile=profile, tenant=tenant, router_url=url, token=token)
    try:
        operator_token = client.resolve_token()
    except (ConfigurationError, SecurityError, ValueError) as exc:
        console.print("[red]✗ Cannot resolve an operator token for agent run:[/red]", soft_wrap=True)
        console.print(f"  {exc}", markup=False, soft_wrap=True)
        raise typer.Exit(1) from exc
    if isinstance(operator_token.project_binding, PlatformBound):
        client = _local_execution_client(client, graph, raw_router_url=url, token_override=token)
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


def _local_execution_client(
    client: CLIClient, graph: str, *, raw_router_url: str | None, token_override: str | None
) -> CLIClient:
    """Return a client that forwards a freshly minted local execution bearer for ``graph``.

    The platform-bound operator credential is exchanged only when no ``--token``
    override is given and ``local_execution_signer`` admits the stored profile for
    its Brain target and the loopback Router target. The graph id is
    ``<project>:<graph>`` or ``project:<project>:<graph>`` with every segment
    non-empty, and Router's own ``project_id_from_agent_id`` derives the project
    from it; the tenant is the single ``--tenant`` value. The bearer lives only
    in the returned client.

    Raises:
        typer.Exit: With code 1 when local signing is not admitted, when
            ``--tenant`` is missing, or when the graph id is not project-qualified.
    """
    from contextunity.cli.auth import local_execution_signer, mint_local_execution_bearer
    from contextunity.core.exceptions import ConfigurationError, SecurityError

    signer = None
    if not token_override:
        with contextlib.suppress(ConfigurationError, SecurityError, ValueError):
            # The raw --url reaches the admission check so a `remote:` prefix is seen before normalization.
            signer = local_execution_signer(
                client.profile,
                brain_url=client.resolve_brain_url(),
                router_url=raw_router_url or client.resolve_router_url(),
            )
    if signer is None:
        console.print(
            "[red]✗ The active operator credential is platform-bound and cannot execute a graph.[/red]",
            soft_wrap=True,
        )
        console.print(
            "  Router graph execution requires a token bound to the graph's project and scoped to one tenant "
            + "with router:execute (ADR-0017); supply it through --token or CU_TOKEN.",
            soft_wrap=True,
        )
        raise typer.Exit(1)

    from contextunity.router.service.mixins.execution.identity import project_id_from_agent_id

    segments = graph.split(":")
    project_id = project_id_from_agent_id(graph) if len(segments) >= 2 and all(segments) else None
    tenant_id = (client.tenant or "").strip()
    if not project_id or not tenant_id:
        console.print(
            "[red]✗ Local graph execution needs a project-qualified graph id and exactly one tenant.[/red]",
            soft_wrap=True,
        )
        console.print(
            "  Pass the graph as <project>:<graph> and the tenant through --tenant.", markup=False, soft_wrap=True
        )
        raise typer.Exit(1)
    operator_token, platform_backend = signer
    bearer = mint_local_execution_bearer(operator_token, platform_backend, project_id=project_id, tenant_id=tenant_id)
    return CLIClient(profile=client.profile, tenant=tenant_id, router_url=raw_router_url, token=bearer)


@agent_app.command("traces")
def agent_traces(
    profile: Annotated[str | None, typer.Option("--profile")] = None,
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
    profile: str | None,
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
        page = await brain.search_trace_inspections(
            tenant_id=tenant,
            agent_id=agent_id,
            hours=hours,
            limit=limit,
        )
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps(page.model_dump(mode="json"), indent=2), soft_wrap=True)
        return

    traces = page.traces
    table = Table(title="Agent Traces")
    table.add_column("Trace ID", style="cyan")
    table.add_column("Agent", style="magenta")
    table.add_column("Status", style="green")
    for trace in traces:
        table.add_row(
            str(trace.id),
            trace.agent_id,
            trace.terminal_status or "—",
        )
    console.print(table)


@agent_app.command("trace")
def agent_trace(
    trace_id: Annotated[UUID, typer.Argument()],
    profile: Annotated[str | None, typer.Option("--profile")] = None,
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Read one terminal Execution Trace through Brain admin authority."""
    asyncio.run(_agent_trace_impl(trace_id, profile, tenant, url, token, as_json))


async def _agent_trace_impl(
    trace_id: UUID,
    profile: str | None,
    tenant: str | None,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    brain = _client(profile=profile, tenant=tenant, url=url, token=token).brain()
    try:
        trace = await brain.get_trace_inspection(str(trace_id), tenant_id=tenant)
    finally:
        await brain.close()
    if trace is None:
        console.print("[red]Execution Trace not found or not visible.[/red]")
        raise typer.Exit(1)
    payload = trace.model_dump(mode="json")
    if as_json:
        console.print(json.dumps(payload, indent=2), soft_wrap=True)
        return
    console.print_json(json.dumps(payload))


__all__ = ["agent_app"]
