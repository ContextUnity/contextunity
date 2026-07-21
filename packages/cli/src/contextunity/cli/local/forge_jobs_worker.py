"""CLI-owned local launcher for the canonical Forge maintenance-job consumer."""

from __future__ import annotations

import asyncio


def run_local_forge_jobs_worker(*, once: bool = False, poll_seconds: float = 1.0) -> None:
    """Run the Forge jobs worker with the local-only HMAC verification posture."""
    from contextunity.cli.local.activation import activate_local_service_config
    from contextunity.forge.jobs.worker import run_worker

    activate_local_service_config("forge")
    asyncio.run(run_worker(once=once, poll_seconds=poll_seconds))


def main() -> None:
    """Start the long-lived local Forge maintenance-job consumer."""
    run_local_forge_jobs_worker()


if __name__ == "__main__":
    main()
