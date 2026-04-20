from unittest.mock import patch

import pytest


@pytest.fixture
def registration_mixin():
    from contextunity.router.service.mixins.registration import RegistrationMixin

    mixin = RegistrationMixin.__new__(RegistrationMixin)
    mixin._project_graphs = {}
    mixin._project_configs = {}
    mixin._project_tools = {}
    return mixin


def test_deregister_multi_graph(registration_mixin):
    """8.10: Deregister supports multiple graphs correctly."""
    registration_mixin._project_graphs["test_project"] = {
        "default": "project:test_project:matcher",
        "matcher": "project:test_project:matcher",
        "chat": "project:test_project:chat",
    }

    with patch("contextunity.router.modules.tools.deregister_tool"):
        deregistered = registration_mixin._deregister_project("test_project")

    assert "test_project" not in registration_mixin._project_graphs
    assert "graph:project:test_project:matcher" in deregistered
    assert "graph:project:test_project:chat" in deregistered
