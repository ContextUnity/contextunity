"""Gunicorn WSGI post-fork and worker shutdown hooks for the SDK runtime."""

from __future__ import annotations

from .client import close_project_runtimes, start_project_runtime


def post_worker_init(worker: object) -> None:
    """Initialize the project SDK runtime after Gunicorn forks a WSGI worker."""
    _ = worker
    start_project_runtime()


def worker_exit(server: object, worker: object) -> None:
    """Close the SDK transports of a stopping WSGI worker; raise ``RuntimeError`` if one does not close in time."""
    _ = server, worker
    close_project_runtimes()


__all__ = ["post_worker_init", "worker_exit"]
