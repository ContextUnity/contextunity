"""Static platform-tool binding universe and lazy runtime registration contract."""

import pytest

_BINDINGS_BY_CATEGORY: dict[str, dict[str, tuple[tuple[str, ...], str] | None]] = {
    "sql": {
        "router_sql_plan": (("router:execute",), "router"),
        "router_sql_validate": (("router:execute",), "router"),
        "router_sql_verify": (("router:execute",), "router"),
        "router_sql_visualizer": (("router:execute",), "router"),
    },
    "content": {
        "router_classify": (("router:execute",), "router"),
        "router_generate_content": (("router:execute",), "router"),
        "router_review_content": (("router:execute",), "router"),
        "router_filter_content": (("router:execute",), "router"),
        "router_plan_content": (("router:execute",), "router"),
        "router_match_semantic": (("router:execute",), "router"),
    },
    "decision": {"classify": (("router:execute_tool",), "router")},
    "rlm": {"router_rlm_process": (("router:execute",), "router")},
    "language": {"language_tool": (("router:execute",), "language")},
    "brain": {
        "brain_search": (("brain:read",), "brain"),
        "brain_memory_read": (("memory:read",), "brain"),
        "brain_get_engram": (("brain:read",), "brain"),
        "brain_memory_write": (("memory:write",), "brain"),
        "brain_blackboard_write": (("memory:write",), "brain"),
        "brain_blackboard_read": (("memory:read",), "brain"),
        "brain_traverse_cell_graph": (("brain:read",), "brain"),
        "brain_upsert": (("brain:write",), "brain"),
        "brain_synapse_query": (("memory:read",), "brain"),
        "brain_synapse_record": (("memory:write",), "brain"),
        "brain_synapse_update_q": (("memory:write",), "brain"),
    },
    "shield": {"shield_scan": (("shield:scan",), "shield")},
    "worker": {
        "worker_start_workflow": (("worker:execute",), "worker"),
        "worker_get_status": (("worker:read",), "worker"),
        "worker_execute_code": (("worker:execute",), "worker"),
        "worker_register_schedules": (("worker:execute",), "worker"),
    },
    "ingest": {"router_file_download": (("router:execute",), "router")},
    "rag": {
        "router_extract_query": None,
        "router_detect_intent": None,
        "router_retrieve": None,
        "router_ground": None,
        "router_generate": None,
        "router_reflect": None,
        "router_suggest": None,
        "router_format_output": None,
        "router_synthesize_results": None,
        "router_web_search": None,
        "router_no_results": None,
    },
}


def test_all_bindings_registered(monkeypatch: pytest.MonkeyPatch) -> None:
    """The clean runtime registry lazily exposes the exact categorical universe."""
    from inspect import iscoroutinefunction, signature

    from contextunity.core.exceptions import PlatformServiceError
    from pydantic import BaseModel

    from contextunity.router.cortex.compiler import platform_registry as platform_registry_module
    from contextunity.router.cortex.compiler.node_executors import platform as platform_module
    from contextunity.router.cortex.compiler.node_executors.platform import (
        get_platform_required_scopes,
    )
    from contextunity.router.cortex.compiler.platform_registry import PlatformToolRegistry
    from contextunity.router.cortex.compiler.platform_tools import register_all_platform_tools

    expected_universe: set[str] = set()
    category_bindings = tuple(
        (category, frozenset(bindings)) for category, bindings in _BINDINGS_BY_CATEGORY.items()
    )
    for index, (_, bindings) in enumerate(category_bindings):
        for _, other_bindings in category_bindings[index + 1 :]:
            assert bindings.isdisjoint(other_bindings)
    for _, bindings in category_bindings:
        expected_universe.update(bindings)
    assert len(expected_universe) == 41

    fresh_registry = PlatformToolRegistry()
    register_all_platform_tools(fresh_registry)
    assert fresh_registry.list_bindings() == sorted(expected_universe)

    original_registry = platform_registry_module.platform_registry
    isolated_registry = PlatformToolRegistry()
    with monkeypatch.context() as isolated:
        isolated.setattr(platform_registry_module, "platform_registry", isolated_registry)
        isolated.setattr(platform_module, "_registry_initialized", False)

        assert isolated_registry.list_bindings() == []
        with pytest.raises(PlatformServiceError, match="router_missing_binding"):
            get_platform_required_scopes("router_missing_binding")
        assert isolated_registry.list_bindings() == sorted(expected_universe)

        assert all(metadata is None for metadata in _BINDINGS_BY_CATEGORY["rag"].values())
        for _, bindings in _BINDINGS_BY_CATEGORY.items():
            for binding, metadata in bindings.items():
                if metadata is None:
                    continue
                required_scopes, service_prefix = metadata
                registration = isolated_registry.get(binding)
                schema = registration.config_schema.model_json_schema()

                assert registration.binding == binding
                assert registration.service_prefix == service_prefix
                assert get_platform_required_scopes(binding) == list(required_scopes)
                assert registration.required_scopes == list(required_scopes)
                assert issubclass(registration.config_schema, BaseModel)
                assert schema["type"] == "object"
                assert isinstance(schema.get("properties"), dict)
                assert iscoroutinefunction(registration.executor)
                assert tuple(signature(registration.executor).parameters)[:2] == ("state", "config")

    assert platform_registry_module.platform_registry is original_registry


pytestmark = pytest.mark.ordinary
