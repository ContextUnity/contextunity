"""Gunicorn WSGI post-fork and worker shutdown hooks for the SDK runtime."""

from __future__ import annotations

from contextunity.core.sdk.bootstrap.preparation import prepare_project
from contextunity.core.sdk.client import close_contextunity_runtimes, initialize_contextunity_runtime

from .client import configured_base_dir


def post_worker_init(worker: object) -> None:
    """Initialize the project SDK runtime after Gunicorn forks a WSGI worker."""
    _ = worker
    project = prepare_project(base_dir=configured_base_dir())
    initialize_contextunity_runtime(
        manifest_path=project.manifest_path,
        project_id=project.project_id,
        router_url=project.router_url,
    )


def worker_exit(server: object, worker: object) -> None:
    """Close process-local SDK transports when Gunicorn stops a WSGI worker."""
    _ = server, worker
    _ = close_contextunity_runtimes()


__all__ = ["post_worker_init", "worker_exit"]
