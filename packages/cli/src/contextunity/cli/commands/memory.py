"""contextunity memory synapses — canonical BrainSynapse record/query/update-q commands."""

from __future__ import annotations

import asyncio
import json
from typing import Annotated

import typer
from contextunity.cli.client import CLIClient
from contextunity.core.types import JsonDict
from rich.console import Console
from rich.table import Table

memory_app = typer.Typer(
    name="memory",
    help="Memory layer commands (ContextBrain via SDK).",
    no_args_is_help=True,
)
synapses_app = typer.Typer(
    name="synapses",
    help="BrainSynapse record/query/update-q commands.",
    no_args_is_help=True,
)
memory_app.add_typer(synapses_app, name="synapses")
console = Console()


def _client(profile: str, tenant: str | None, url: str | None, token: str | None) -> CLIClient:
    return CLIClient(profile=profile, tenant=tenant, url=url, token=token)


@synapses_app.command("query")
def synapses_query(
    profile: Annotated[str, typer.Option("--profile")] = "default",
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    action_type: Annotated[str | None, typer.Option("--action-type")] = None,
    agent_id: Annotated[str | None, typer.Option("--agent-id")] = None,
    node_role: Annotated[str | None, typer.Option("--node-role")] = None,
    status: Annotated[str | None, typer.Option("--status")] = None,
    scope_path: Annotated[str | None, typer.Option("--scope-path")] = None,
    min_q: Annotated[float, typer.Option("--min-q")] = 0.6,
    limit: Annotated[int, typer.Option("--limit")] = 5,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Query BrainSynapses ranked by q_composite."""
    asyncio.run(
        _synapses_query_impl(
            profile, tenant, action_type, agent_id, node_role, status, scope_path, min_q, limit, url, token, as_json
        )
    )


async def _synapses_query_impl(
    profile: str,
    tenant: str | None,
    action_type: str | None,
    agent_id: str | None,
    node_role: str | None,
    status: str | None,
    scope_path: str | None,
    min_q: float,
    limit: int,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        records = await brain.query_synapses(
            tenant_id=tenant,
            action_type=action_type,
            agent_id=agent_id,
            node_role=node_role,
            status=status,
            scope_path=scope_path,
            min_q=min_q,
            limit=limit,
        )
    finally:
        await brain.close()

    if as_json:
        console.print(
            json.dumps({"synapses": [dict(record) for record in records]}, indent=2, default=str), soft_wrap=True
        )
        return

    table = Table(title="BrainSynapses")
    table.add_column("ID", style="cyan")
    table.add_column("Agent", style="magenta")
    table.add_column("Action", style="green")
    table.add_column("Role")
    table.add_column("Q composite")
    for record in records:
        table.add_row(
            record.get("id", ""),
            record.get("agent_id", ""),
            record.get("action_type", ""),
            record.get("node_role", ""),
            f"{record.get('q_composite', 0.0):.3f}",
        )
    console.print(table)


@synapses_app.command("record")
def synapses_record(
    agent_id: Annotated[str, typer.Option(..., "--agent-id", help="Agent/actor/node owner.")],
    action_type: Annotated[str, typer.Option(..., "--action-type", help="e.g. 'plan', 'tool_call', 'route'.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    tenant: Annotated[str | None, typer.Option("--tenant", "-t")] = None,
    action_data: Annotated[str | None, typer.Option("--action-data", help="JSON object string.")] = None,
    node_role: Annotated[str, typer.Option("--node-role")] = "worker",
    status: Annotated[str, typer.Option("--status")] = "active",
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Record one BrainSynapse learning trace."""
    parsed_action_data = json.loads(action_data) if action_data else None
    asyncio.run(
        _synapses_record_impl(
            agent_id, action_type, profile, tenant, parsed_action_data, node_role, status, url, token, as_json
        )
    )


async def _synapses_record_impl(
    agent_id: str,
    action_type: str,
    profile: str,
    tenant: str | None,
    action_data: JsonDict | None,
    node_role: str,
    status: str,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=tenant, url=url, token=token)
    brain = client.brain()
    try:
        result = await brain.record_synapse(
            tenant_id=tenant,
            agent_id=agent_id,
            action_type=action_type,
            action_data=action_data,
            node_role=node_role,
            status=status,
        )
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps(dict(result), indent=2, default=str), soft_wrap=True)
        return

    console.print(f"Recorded Synapse: {result.get('id')}")


@synapses_app.command("update-q")
def synapses_update_q(
    synapse_id: Annotated[str, typer.Option(..., "--synapse-id", help="Target Synapse ID.")],
    profile: Annotated[str, typer.Option("--profile")] = "default",
    q_action: Annotated[float | None, typer.Option("--q-action")] = None,
    q_hypothesis: Annotated[float | None, typer.Option("--q-hypothesis")] = None,
    q_relevance: Annotated[float | None, typer.Option("--q-relevance")] = None,
    fault_class: Annotated[str | None, typer.Option("--fault-class")] = None,
    review_id: Annotated[str | None, typer.Option("--review-id")] = None,
    event_id: Annotated[str | None, typer.Option("--event-id")] = None,
    url: Annotated[str | None, typer.Option("--url")] = None,
    token: Annotated[str | None, typer.Option("--token")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Update Q-values/fault/status on one tenant-owned BrainSynapse.

    Tenant ownership of the target Synapse is enforced server-side from the
    resolved token — there is no ``--tenant`` override here.
    """
    asyncio.run(
        _synapses_update_q_impl(
            synapse_id,
            profile,
            q_action,
            q_hypothesis,
            q_relevance,
            fault_class,
            review_id,
            event_id,
            url,
            token,
            as_json,
        )
    )


async def _synapses_update_q_impl(
    synapse_id: str,
    profile: str,
    q_action: float | None,
    q_hypothesis: float | None,
    q_relevance: float | None,
    fault_class: str | None,
    review_id: str | None,
    event_id: str | None,
    url: str | None,
    token: str | None,
    as_json: bool,
) -> None:
    client = _client(profile=profile, tenant=None, url=url, token=token)
    brain = client.brain()
    try:
        result = await brain.update_synapse_q(
            synapse_id=synapse_id,
            q_action=q_action,
            q_hypothesis=q_hypothesis,
            q_relevance=q_relevance,
            fault_class=fault_class,
            review_id=review_id,
            event_id=event_id,
        )
    finally:
        await brain.close()

    if as_json:
        console.print(json.dumps(dict(result), indent=2, default=str), soft_wrap=True)
        return

    console.print(f"Updated Synapse: {result.get('id')} -> q_composite={result.get('q_composite')}")


__all__ = ["memory_app"]
