"""Removed legacy retention entrypoint.

Conversation Record synthesis and bounded cleanup are owned by ``run_memory_synthesis``.
Keeping this tombstone makes stale direct imports fail closed without minting a
Brain service token or accepting an operator-supplied endpoint.
"""

from __future__ import annotations

from contextunity.worker.core.exceptions import WorkerValidationError


async def run_retention() -> None:
    """Reject the removed ungated retention workflow."""
    raise WorkerValidationError("run_retention was removed; use the gated memory-synthesis workflow")


def main() -> None:
    """Reject direct execution of the removed retention module."""
    raise SystemExit("retention was removed; run `contextworker memory-synthesis --tenant <tenant>`")


if __name__ == "__main__":
    main()


__all__ = ["run_retention"]
