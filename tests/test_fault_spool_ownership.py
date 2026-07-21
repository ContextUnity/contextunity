"""FaultSpool storage is owned by Router, not the shared Core package."""

from __future__ import annotations

from importlib.util import find_spec


def test_fault_spool_storage_is_router_owned() -> None:
    """Keep Router-local SQLite/WAL runtime out of the shared SDK package."""
    assert find_spec("contextunity.core.fault_spool") is None
    assert find_spec("contextunity.router.cortex.fault_spool_store") is not None
