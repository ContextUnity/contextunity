"""Owner tests split from the Forge durable job suite."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.forge.jobs.errors import (
    ForgeJobHandlerError,
)


def test_refresh_artifact_enumeration_rejects_over_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.workspace.code_map import code_map_publication

    monkeypatch.setattr(code_map_publication, "MAX_CODE_MAP_ARTIFACTS", 1)
    (tmp_path / ".code-map.first.sqlite").touch()
    (tmp_path / ".code-map.second.sqlite").touch()

    with pytest.raises(ForgeJobHandlerError, match="artifact_limit"):
        code_map_publication.refresh_artifacts(tmp_path)
