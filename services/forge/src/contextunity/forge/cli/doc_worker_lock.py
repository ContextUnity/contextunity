"""Deprecated compatibility alias for the canonical Forge worker lock."""

from contextunity.forge.jobs.worker_lock import ForgeWorkerLock

DocWorkerLock = ForgeWorkerLock

__all__ = ["DocWorkerLock"]
