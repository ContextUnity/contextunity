"""Seed the Agent table with known ContextUnity ecosystem agents.

Usage:
    python manage.py seed_agents
"""

from django.core.management.base import BaseCommand

from contextunity.view.models import Agent

# ── Known ecosystem agents ────────────────────────────────────────
AGENTS = [
    # contextunity.router agents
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
    # contextunity.brain agents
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
    # contextunity.worker agents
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
    # contextunity.zero (Privacy)
    {
        "agent_id": "zero:privacy_analyzer",
        "agent_name": "Privacy Analyzer",
        "service": "contextunity.zero",
        "agent_type": "analyzer",
        "status": "active",
        "permissions": ["zero:analyze"],
        "allowed_tools": [],
        "config": {},
    },
    # NOTE: External project agents (e.g. NSZU, Traverse) self-register
    # dynamically via Router's RegisterManifest gRPC call on project startup.
    # Do NOT add project-specific entries here — this file must stay platform-agnostic.
]


class Command(BaseCommand):
    help = "Seed Agent table with known ContextUnity ecosystem agents."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete all existing agents before seeding.",
        )

    def handle(self, *args, **options):
        if options["reset"]:
            deleted, _ = Agent.objects.all().delete()
            self.stdout.write(self.style.WARNING(f"Deleted {deleted} existing agents."))

        created = 0
        updated = 0

        for agent_data in AGENTS:
            agent_id = agent_data.pop("agent_id")
            obj, was_created = Agent.objects.update_or_create(
                agent_id=agent_id,
                defaults=agent_data,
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
