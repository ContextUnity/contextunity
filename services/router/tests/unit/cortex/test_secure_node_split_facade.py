"""Regression guards for secure-node facade behavior after the module split."""

from __future__ import annotations

import pytest

from contextunity.router.cortex import secure_node
from contextunity.router.cortex import secure_node_execution as execution
from contextunity.router.cortex import secure_node_prompt as prompt
from contextunity.router.cortex import secure_node_security as security
from contextunity.router.cortex.types import GraphState


class _CaptureLogger:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def debug(self, message: str, *args: object) -> None:
        _ = args
        self.messages.append(("debug", message))

    def warning(self, message: str, *args: object) -> None:
        _ = args
        self.messages.append(("warning", message))


def test_original_secure_node_dependency_names_remain_available() -> None:
    expected = (
        "TokenBuilder",
        "SecurityError",
        "STATE_TOP_LEVEL_KEYS",
        "active_graph_runtime_config",
        "append_provenance",
        "get_current_access_token",
        "get_node_attr",
        "get_node_config",
        "inspect",
        "is_json_dict",
        "logger",
        "metadata_graph_key",
        "metadata_project_config",
        "perf_counter",
        "reset_current_access_token",
        "set_current_access_token",
    )
    assert all(hasattr(secure_node, name) for name in expected)


def test_moved_closures_observe_late_facade_replacements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    marker = object()
    state: GraphState = {}
    logger = _CaptureLogger()

    def fake_builder() -> object:
        return marker

    def fake_clock() -> float:
        return 42.0

    def fake_project_config(value: GraphState) -> dict[str, object]:
        assert value is state
        return {"patched": True}

    monkeypatch.setattr(secure_node, "TokenBuilder", fake_builder)
    monkeypatch.setattr(secure_node, "perf_counter", fake_clock)
    monkeypatch.setattr(secure_node, "metadata_project_config", fake_project_config)
    monkeypatch.setattr(secure_node, "logger", logger)
    monkeypatch.setattr(secure_node, "STATE_TOP_LEVEL_KEYS", frozenset({"allowed"}))

    assert security.TokenBuilder() is marker
    assert execution.perf_counter() == 42.0
    assert prompt.metadata_project_config(state) == {"patched": True}
    assert {"allowed", "leaked"} - execution.STATE_TOP_LEVEL_KEYS == {"leaked"}
    security.logger.debug("security")
    execution.logger.warning("execution")
    assert logger.messages == [("debug", "security"), ("warning", "execution")]
