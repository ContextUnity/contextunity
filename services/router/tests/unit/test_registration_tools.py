"""Tests for registration_tools strict graph-scoped parsing."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload

from contextunity.router.service.registration_tools import registered_federated_tool_names


def test_registered_federated_tool_names_reads_graph_config() -> None:
    bundle: ContextUnitPayload = {
        "graph": {
            "analytics": {
                "config": {
                    "federated_tools": [
                        {
                            "name": "execute_analytics_sql",
                            "type": "bidi",
                            "description": "Run SQL",
                            "config": {"graph_key": "analytics"},
                        }
                    ]
                }
            }
        },
    }

    assert registered_federated_tool_names(bundle, project_id="acme-proj") == [
        "execute_analytics_sql"
    ]


def test_registered_federated_tool_names_rejects_mismatched_project_id() -> None:
    bundle: ContextUnitPayload = {
        "graph": {
            "analytics": {
                "config": {
                    "federated_tools": [
                        {
                            "name": "execute_analytics_sql",
                            "type": "bidi",
                            "description": "Run SQL",
                            "config": {"project_id": "other-proj"},
                        }
                    ]
                }
            }
        }
    }

    with pytest.raises(ConfigurationError, match="does not match bundle project_id"):
        registered_federated_tool_names(bundle, project_id="acme-proj")


def test_registered_federated_tool_names_rejects_non_object_entries() -> None:
    bundle: ContextUnitPayload = {
        "graph": {"analytics": {"config": {"federated_tools": ["not-an-object"]}}}
    }

    with pytest.raises(ConfigurationError, match="must be an object"):
        registered_federated_tool_names(bundle, project_id="acme-proj")


pytestmark = pytest.mark.ordinary
