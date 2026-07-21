"""Deprecated compatibility launcher for the canonical Forge jobs worker."""

from contextunity.cli.local.forge_jobs_worker import (
    main,
    run_local_forge_jobs_worker,
)

run_local_forge_docs_worker = run_local_forge_jobs_worker

__all__ = ["main", "run_local_forge_docs_worker"]


if __name__ == "__main__":
    main()
