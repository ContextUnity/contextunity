"""In-process bounded observation scope with no external callback transport."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager


@contextmanager
def observation_scope(
    *, name: str, attributes: object | None = None
) -> Generator[dict[str, object]]:
    """Expose an ephemeral result bag for local instrumentation only."""
    _ = (name, attributes)
    state: dict[str, object] = {}
    yield state


__all__ = ["observation_scope"]
