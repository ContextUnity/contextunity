"""Run-scoped completed Brain cell-search cache."""

from __future__ import annotations

from contextvars import ContextVar, Token

from .contracts import CellSearchResultSet


class BrainReadRunCache:
    """One-run immutable-result cache keyed by full request identity."""

    def __init__(self) -> None:
        self._values: dict[str, CellSearchResultSet] = {}

    def get(self, key: str) -> CellSearchResultSet | None:
        return self._values.get(key)

    def put(self, key: str, value: CellSearchResultSet) -> None:
        if value.scope_policy_decision == "applied":
            self._values[key] = value


_active_brain_read_run_cache: ContextVar[BrainReadRunCache | None] = ContextVar(
    "brain_read_run_cache",
    default=None,
)


def install_brain_read_run_cache() -> tuple[BrainReadRunCache, Token[BrainReadRunCache | None]]:
    """Install a fresh completed-result cache for one graph run."""
    cache = BrainReadRunCache()
    return cache, _active_brain_read_run_cache.set(cache)


def get_active_brain_read_run_cache() -> BrainReadRunCache | None:
    return _active_brain_read_run_cache.get()


def reset_brain_read_run_cache(
    cache: BrainReadRunCache,
    token: Token[BrainReadRunCache | None],
) -> None:
    current = _active_brain_read_run_cache.get()
    if current is cache:
        _active_brain_read_run_cache.reset(token)
        return
    previous = token.old_value
    if previous is Token.MISSING and current is None:
        return
    if current is previous:
        return
    raise RuntimeError("Brain-read run cache context does not match current or restored cache")


__all__ = [
    "BrainReadRunCache",
    "get_active_brain_read_run_cache",
    "install_brain_read_run_cache",
    "reset_brain_read_run_cache",
]
