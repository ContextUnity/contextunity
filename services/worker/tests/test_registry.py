"""Tests for WorkerRegistry."""

from __future__ import annotations

import importlib
from types import ModuleType

import pytest
from contextunity.worker.core.registry import WorkerRegistry, get_registry
from contextunity.worker.jobs import register_all


class TestWorkerRegistry:
    """Public register/lookup/enable/queue grouping on a fresh registry."""

    def test_register_lookup_enable_and_queue_grouping(self) -> None:
        registry = WorkerRegistry()
        registry.register(name="test-mod", queue="test-queue", workflows=[], activities=[])
        registry.register(name="dup", queue="q1")
        registry.register(name="dup", queue="q2")
        registry.register(name="shared-a", queue="shared")
        registry.register(name="shared-b", queue="shared")
        registry.register(name="solo", queue="solo")
        registry.register(name="off", queue="solo")
        registry.disable_module("off")

        mod = registry.get_module("test-mod")
        assert mod is not None
        assert mod.name == "test-mod"
        assert mod.queue == "test-queue"
        assert mod.workflows == []
        assert mod.activities == []
        assert mod.enabled is True
        duplicate = registry.get_module("dup")
        assert duplicate is not None
        assert duplicate.queue == "q1"
        assert registry.get_module("nope") is None

        names = {module.name for module in registry.get_all_modules()}
        assert names == {"test-mod", "dup", "shared-a", "shared-b", "solo", "off"}
        enabled_names = {module.name for module in registry.get_enabled_modules()}
        assert "off" not in enabled_names
        assert enabled_names == names - {"off"}

        queues = registry.get_queues()
        assert {module.name for module in queues["shared"]} == {"shared-a", "shared-b"}
        assert {module.name for module in queues["solo"]} == {"solo"}
        assert "off" not in {module.name for grouped in queues.values() for module in grouped}

        registry.enable_module("off")
        reenabled = registry.get_module("off")
        assert reenabled is not None
        assert reenabled.enabled is True
        assert "off" in {module.name for module in registry.get_enabled_modules()}


class TestGetRegistry:
    """Test global registry singleton."""

    def test_returns_same_instance(self) -> None:
        assert get_registry() is get_registry()


def test_builtin_jobs_register_memory_synthesis_module() -> None:
    registry = WorkerRegistry()
    register_all(registry)

    module = registry.get_module("memory-synthesis")
    assert module is not None
    assert module.queue == "memory-synthesis"
    assert module.workflows
    assert module.activities


def test_builtin_jobs_do_not_register_unauthenticated_orchestrator_workflows() -> None:
    """Token-less tool/graph workflows must never be served from a built-in task queue."""
    registry = WorkerRegistry()
    register_all(registry)

    modules = registry.get_all_modules()
    workflow_names = {wf.__name__ for m in modules for wf in m.workflows}

    assert {m.name for m in modules} == {"memory-synthesis", "embedding-enrichment"}
    assert workflow_names.isdisjoint({"ExecuteToolWorkflow", "ExecuteGraphWorkflow"})


def test_embedding_module_registers_split_temporal_activities() -> None:
    registry = WorkerRegistry()
    register_all(registry)

    module = registry.get_module("embedding-enrichment")
    assert module is not None
    assert len(module.activities) == 3


def test_builtin_discovery_propagates_nested_import_error_and_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Required built-ins do not hide dependency failures or poison discovery state."""
    registry = WorkerRegistry()
    original_import_module = importlib.import_module
    attempts = 0

    def _import_module(name: str, package: str | None = None) -> ModuleType:
        nonlocal attempts
        if name == "contextunity.worker.jobs":
            attempts += 1
            if attempts == 1:
                raise ImportError("missing nested built-in dependency")
        return original_import_module(name, package)

    monkeypatch.setattr(importlib, "import_module", _import_module)

    with pytest.raises(ImportError, match="missing nested built-in dependency"):
        registry.discover_plugins()

    registry.discover_plugins()

    assert attempts == 2
    assert registry.get_module("memory-synthesis") is not None
