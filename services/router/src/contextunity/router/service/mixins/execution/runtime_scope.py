"""Request execution scope independent of optional runtime evidence."""

from __future__ import annotations

from contextvars import Token
from dataclasses import dataclass

from contextunity.router.cortex.brain_reads.run_cache import (
    BrainReadRunCache,
    install_brain_read_run_cache,
    reset_brain_read_run_cache,
)


@dataclass(frozen=True, slots=True)
class ExecutionScope:
    """Owned process-local state for exactly one Router execution."""

    brain_read_cache: BrainReadRunCache
    brain_read_cache_token: Token[BrainReadRunCache | None]


def setup_execution_scope() -> ExecutionScope:
    """Install fresh state for one execution, preserving a nested parent."""
    cache, token = install_brain_read_run_cache()
    return ExecutionScope(brain_read_cache=cache, brain_read_cache_token=token)


def reset_execution_scope(scope: ExecutionScope) -> None:
    """Restore the parent execution scope idempotently after termination."""
    reset_brain_read_run_cache(scope.brain_read_cache, scope.brain_read_cache_token)


__all__ = ["ExecutionScope", "reset_execution_scope", "setup_execution_scope"]
