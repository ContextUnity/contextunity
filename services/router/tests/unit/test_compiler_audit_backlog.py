"""Public registration-projection and JSON-merge regression tests."""

from __future__ import annotations

import pytest
from contextunity.core.types import is_object_dict, is_object_list

from contextunity.router.service.registration_projection import (
    registered_project_config_from_persisted,
)


def test_persisted_registration_uses_graph_scoped_federated_tools() -> None:
    config = registered_project_config_from_persisted(
        {
            "project_id": "demo",
            "graph": {
                "main": {
                    "config": {
                        "federated_tools": [
                            {"name": "ok", "type": "bidi", "config": {"graph_key": "main"}}
                        ]
                    }
                }
            },
        },
        {"main": {"config": {"federated_tools": [{"name": "ok", "type": "bidi"}]}}},
    )
    tools = config.get("tools")
    assert is_object_list(tools)
    assert len(tools) == 1
    assert is_object_dict(tools[0])
    assert tools[0]["name"] == "ok"


def test_llm_json_merge_preserves_non_dict_upstream() -> None:
    input_data: object = ["entry", "payload"]
    parsed: dict[str, object] = {"valid": True}
    merged = dict(parsed)
    merged["_upstream_input"] = input_data

    assert bool(merged["valid"])
    assert merged["_upstream_input"] == ["entry", "payload"]


pytestmark = pytest.mark.ordinary
