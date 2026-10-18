"""Hash-match replay must treat Redis as the registration source of truth."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.router.service.mixins.execution.types import ProjectGraphMap
from contextunity.router.service.registration_hash_replay import (
    require_hash_matched_default_graph,
)

_PROJECT_ID = "replay-project"
_DEFAULT_GRAPH = "project:replay-project:default"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "incomplete_graph_map",
    [
        pytest.param({}, id="empty"),
        pytest.param({"named": "project:replay-project:named"}, id="default-less"),
    ],
)
async def test_hash_match_restores_empty_or_default_less_graph_map(
    incomplete_graph_map: dict[str, str],
) -> None:
    """Incomplete memory state must be replaced by the persisted registration."""
    project_graphs: ProjectGraphMap = {_PROJECT_ID: incomplete_graph_map}
    restore_calls = 0

    async def restore(project_id: str) -> bool:
        nonlocal restore_calls
        assert project_id == _PROJECT_ID
        restore_calls += 1
        project_graphs[_PROJECT_ID] = {"default": _DEFAULT_GRAPH}
        return True

    default_graph = await require_hash_matched_default_graph(
        project_id=_PROJECT_ID,
        project_graphs=project_graphs,
        restore_project=restore,
    )

    assert restore_calls == 1
    assert default_graph == _DEFAULT_GRAPH


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure_mode",
    [
        pytest.param("payload-absent", id="payload-absent"),
        pytest.param("corrupt-payload", id="corrupt-payload"),
    ],
)
async def test_hash_match_fails_closed_when_persistence_cannot_restore(
    failure_mode: str,
) -> None:
    """An absent or corrupt Redis payload cannot produce a successful replay."""

    async def restore(project_id: str) -> bool:
        assert project_id == _PROJECT_ID
        assert failure_mode in {"payload-absent", "corrupt-payload"}
        return False

    with pytest.raises(ConfigurationError, match="no registered non-empty default graph"):
        await require_hash_matched_default_graph(
            project_id=_PROJECT_ID,
            project_graphs={},
            restore_project=restore,
        )


@pytest.mark.asyncio
async def test_hash_match_fails_closed_when_restore_has_no_default_graph() -> None:
    """A restored graph map without a string default is not a valid replay."""
    project_graphs: ProjectGraphMap = {}

    async def restore(project_id: str) -> bool:
        assert project_id == _PROJECT_ID
        project_graphs[_PROJECT_ID] = {"named": "project:replay-project:named"}
        return True

    with pytest.raises(ConfigurationError, match="no registered non-empty default graph"):
        await require_hash_matched_default_graph(
            project_id=_PROJECT_ID,
            project_graphs=project_graphs,
            restore_project=restore,
        )


@pytest.mark.asyncio
async def test_hash_match_succeeds_empty_default_graph_for_standalone_tools_only() -> None:
    """Standalone tools only project legitimately has an empty default graph."""

    async def restore(project_id: str) -> bool:
        return True

    graph = await require_hash_matched_default_graph(
        project_id=_PROJECT_ID,
        project_graphs={},
        restore_project=restore,
        is_standalone_tools_only=True,
    )
    assert graph == ""


pytestmark = pytest.mark.ordinary
