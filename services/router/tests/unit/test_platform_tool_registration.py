"""Platform tool registration — every tool file MUST be wired into the registry.

RED test: verify that all tool modules' register functions are called,
and the bindings they register are resolvable at compile time.
"""

from __future__ import annotations

import pytest

from contextunity.router.cortex.graphs.compiler.platform_registry import PlatformToolRegistry


@pytest.fixture()
def registry() -> PlatformToolRegistry:
    """Fresh registry with all tools registered."""
    r = PlatformToolRegistry()
    from contextunity.router.cortex.graphs.compiler.platform_tools import (
        register_all_platform_tools,
    )

    register_all_platform_tools(r)
    return r


# ─── Content tools (Phase 5b) ────────────────────────────────────────────────


_CONTENT_BINDINGS = [
    "router_classify",
    "router_generate_content",
    "router_review_content",
    "router_filter_content",
    "router_plan_content",
    "router_match_semantic",
]


@pytest.mark.parametrize("binding", _CONTENT_BINDINGS)
def test_content_tool_registered(registry: PlatformToolRegistry, binding: str):
    """Content tools must be resolvable — news_pipeline.yaml references them."""
    assert registry.has(binding), (
        f"'{binding}' not registered. content.py exports register_router_content_tools() "
        f"but it's not called from register_all_platform_tools()."
    )


# ─── RLM tool (Phase 5d) ─────────────────────────────────────────────────────


def test_rlm_tool_registered(registry: PlatformToolRegistry):
    """router_rlm_process must be registered — rlm_bulk_matcher.yaml requires it."""
    assert registry.has("router_rlm_process"), (
        "router_rlm_process not registered. rlm.py exports register_router_rlm_tools() "
        "but it's not called from register_all_platform_tools()."
    )


# ─── Language tool ────────────────────────────────────────────────────────────


def test_language_tool_registered(registry: PlatformToolRegistry):
    """language_tool must be registered — enricher/news templates use it."""
    assert registry.has("language_tool"), (
        "language_tool not registered. language.py exports register_language_tools() "
        "but it's not called from register_all_platform_tools()."
    )


# ─── Brain tools ─────────────────────────────────────────────────────────────


_BRAIN_BINDINGS = [
    "brain_search",
    "brain_memory_read",
    "brain_memory_write",
    "brain_blackboard_write",
    "brain_blackboard_read",
    "brain_kg_query",
    "brain_upsert",
]


@pytest.mark.parametrize("binding", _BRAIN_BINDINGS)
def test_brain_tool_registered(registry: PlatformToolRegistry, binding: str):
    """Brain tools must be registered for retrieval_augmented + memory injection."""
    assert registry.has(binding), f"'{binding}' not registered from brain.py"


# ─── Shield tools ────────────────────────────────────────────────────────────


_SHIELD_BINDINGS = [
    "shield_scan",
    "shield_evaluate_policy",
    "shield_check_compliance",
    "shield_record_audit",
    "shield_encrypt",
    "shield_decrypt",
]


@pytest.mark.parametrize("binding", _SHIELD_BINDINGS)
def test_shield_tool_registered(registry: PlatformToolRegistry, binding: str):
    """Shield tools must be registered for security-sensitive graph nodes."""
    assert registry.has(binding), f"'{binding}' not registered from shield.py"


# ─── Worker tools ─────────────────────────────────────────────────────────────


_WORKER_BINDINGS = [
    "worker_start_workflow",
    "worker_get_status",
    "worker_execute_code",
    "worker_register_schedules",
]


@pytest.mark.parametrize("binding", _WORKER_BINDINGS)
def test_worker_tool_registered(registry: PlatformToolRegistry, binding: str):
    """Worker tools must be registered for durable workflow orchestration."""
    assert registry.has(binding), f"'{binding}' not registered from worker.py"


# ─── Zero tools ──────────────────────────────────────────────────────────────


_ZERO_BINDINGS = [
    "zero_anonymize",
    "zero_deanonymize",
    "zero_scan_pii",
    "zero_process_prompt",
]


@pytest.mark.parametrize("binding", _ZERO_BINDINGS)
def test_zero_tool_registered(registry: PlatformToolRegistry, binding: str):
    """Zero tools must be registered for PII anonymization nodes."""
    assert registry.has(binding), f"'{binding}' not registered from zero.py"
