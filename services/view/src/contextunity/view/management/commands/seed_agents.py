"""Seed the Agent table with known ContextUnity ecosystem agents.

Usage:
    python manage.py seed_agents
"""

from __future__ import annotations

from argparse import ArgumentParser
from typing import TypedDict

from contextunity.core.narrowing import str_list_as_json
from contextunity.core.types import JsonDict
from django.core.management.base import BaseCommand

from contextunity.view.models import Agent


class SeedAgentRecord(TypedDict):
    agent_id: str
    agent_name: str
    service: str
    agent_type: str
    status: str
    permissions: list[str]
    allowed_tools: list[str]
    config: JsonDict


AGENTS: list[SeedAgentRecord] = [
    {
        "agent_id": "router:dispatcher",
        "agent_name": "Dispatcher",
        "service": "contextunity.router",
        "agent_type": "dispatcher",
        "status": "active",
        "permissions": ["router:execute", "brain:read", "brain:write"],
        "allowed_tools": ["*"],
        "config": {"graph": "rag_retrieval", "mode": "agent"},
    },
    {
        "agent_id": "router:reflect_dispatcher",
        "agent_name": "Reflect Dispatcher",
        "service": "contextunity.router",
        "agent_type": "dispatcher",
        "status": "active",
        "permissions": ["router:execute", "brain:read", "brain:write"],
        "allowed_tools": ["*"],
        "config": {"graph": "rag_retrieval", "mode": "agent", "reflect": True},
    },
    {
        "agent_id": "brain:knowledge_handler",
        "agent_name": "Knowledge Handler",
        "service": "contextunity.brain",
        "agent_type": "handler",
        "status": "active",
        "permissions": ["brain:read", "brain:write"],
        "allowed_tools": [],
        "config": {},
    },
    {
        "agent_id": "brain:commerce_handler",
        "agent_name": "Commerce Handler",
        "service": "contextunity.brain",
        "agent_type": "handler",
        "status": "active",
        "permissions": ["brain:read", "brain:write"],
        "allowed_tools": [],
        "config": {},
    },
    {
        "agent_id": "brain:memory_handler",
        "agent_name": "Memory Handler",
        "service": "contextunity.brain",
        "agent_type": "handler",
        "status": "active",
        "permissions": ["brain:read", "brain:write"],
        "allowed_tools": [],
        "config": {"layers": ["episodic", "entity", "knowledge"]},
    },
    {
        "agent_id": "worker:temporal_orchestrator",
        "agent_name": "Temporal Orchestrator",
        "service": "contextunity.worker",
        "agent_type": "orchestrator",
        "status": "active",
        "permissions": ["worker:execute", "brain:read", "brain:write"],
        "allowed_tools": [],
        "config": {},
    },
]


class Command(BaseCommand):
    """Seed Agent table with known ContextUnity ecosystem agents."""

    help = "Seed Agent table with known ContextUnity ecosystem agents."

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing agents before seeding.",
        )

    def handle(self, *args: object, **options: object) -> None:
        if options["reset"]:
            deleted, _ = Agent.objects.all().delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} existing agents."))

        created = 0
        updated = 0

        for agent_data in AGENTS:
            agent_id = agent_data["agent_id"]
            defaults: JsonDict = {
                "agent_name": agent_data["agent_name"],
                "agent_type": agent_data["agent_type"],
                "status": agent_data["status"],
                "permissions": str_list_as_json(agent_data["permissions"]),
                "allowed_tools": str_list_as_json(agent_data["allowed_tools"]),
                "config": agent_data["config"],
            }
            _, was_created = Agent.objects.update_or_create(
                agent_id=agent_id,
                defaults=defaults,
            )
            if was_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f"  ✅ Created: {agent_id}"))
            else:
                updated += 1
                self.stdout.write(f"  🔄 Updated: {agent_id}")

        self.stdout.write(
            self.style.SUCCESS(
                f"\nDone: {created} created, {updated} updated, {len(AGENTS)} total."
            )
        )
