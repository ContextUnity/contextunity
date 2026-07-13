"""Single task → catalog capability taxonomy for CheapestViable.

``task_type`` on :class:`ModelSelectionRequest` is the product task name.
Catalog rows expose capability tags (``extract``, ``reason``, …) and optional
``allowed_features``. Matching is **one** function — no dual filters.
"""

from __future__ import annotations

from .catalog import ModelCatalogEntry

# Product task_type → required capability tags (any match is enough).
TASK_CAPABILITIES: dict[str, frozenset[str]] = {
    "memory_extract": frozenset({"extract"}),
    "extract": frozenset({"extract"}),
    "extraction": frozenset({"extract"}),
    "summarize": frozenset({"summarize"}),
    "summarization": frozenset({"summarize"}),
    "reason": frozenset({"reason"}),
    "reasoning": frozenset({"reason"}),
    "classification": frozenset({"reason"}),
    "llm_prompt": frozenset({"reason", "summarize", "extract"}),
    "final_response": frozenset({"reason", "summarize"}),
    "plan": frozenset({"reason"}),
    "route": frozenset({"reason"}),
    "tool_call": frozenset({"reason", "extract"}),
    "node_execution": frozenset({"reason", "extract", "summarize"}),
}


def capabilities_for_task(task_type: str) -> frozenset[str]:
    """Capabilities that satisfy ``task_type``.

    Unknown / empty task types return an empty set (no capability match) so
    callers must pin via ``allowed_features`` or use a known taxonomy key.
    """
    key = task_type.strip()
    if not key:
        return frozenset()
    return TASK_CAPABILITIES.get(key, frozenset())


def catalog_allows_task(entry: ModelCatalogEntry, task_type: str) -> bool:
    """Whether a catalog row may serve ``task_type``.

    Rules (first match wins for allow):

    1. ``allowed_features`` contains ``*`` → allow
    2. ``allowed_features`` contains exact ``task_type`` → allow
    3. Catalog ``capabilities`` empty → **deny** (must declare capabilities)
    4. Intersection of catalog capabilities with ``capabilities_for_task`` → allow
    5. Else deny (including unknown task types with no feature pin)
    """
    if "*" in entry.allowed_features:
        return True
    if task_type in entry.allowed_features:
        return True
    if not entry.capabilities:
        return False
    needed = capabilities_for_task(task_type)
    if not needed:
        return False
    return bool(entry.capabilities & needed)


__all__ = [
    "TASK_CAPABILITIES",
    "capabilities_for_task",
    "catalog_allows_task",
]
