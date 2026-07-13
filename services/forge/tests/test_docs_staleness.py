"""Documentation staleness boundary tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import ConfigurationError


class _Brain:
    async def query_all_cells(self, **_kwargs: object) -> list[dict[str, object]]:
        return [
            {
                "metadata": {
                    "source_path": "../outside.txt",
                    "file_hash": "sha256:stored",
                }
            }
        ]

    async def close(self) -> None:
        return None


@pytest.mark.asyncio
async def test_staleness_rejects_source_path_outside_monorepo(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.lab.mcp.tools import ingestion

    root = tmp_path / "repo"
    root.mkdir()
    monkeypatch.setattr(
        ingestion,
        "get_config",
        lambda: SimpleNamespace(monorepo_path=root, brain_tenant="_doc"),
    )

    stale = await ingestion._check_staleness_impl(_Brain())

    assert stale == [
        {
            "source_path": "../outside.txt",
            "reason": "invalid_source_path",
            "stored_hash": "sha256:store",
        }
    ]


@pytest.mark.asyncio
async def test_cleanup_stale_fails_closed_without_delete_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from contextlib import asynccontextmanager

    from contextunity.forge.lab.mcp.tools import ingestion

    @asynccontextmanager
    async def _brain_context():
        yield _Brain()

    monkeypatch.setattr(ingestion, "_open_brain", _brain_context)
    monkeypatch.setattr(ingestion, "_check_staleness_impl", lambda _brain: _async_stale())

    with pytest.raises(ConfigurationError, match="Brain delete contract"):
        await ingestion.cleanup_stale(dry_run=False)


async def _async_stale() -> list[dict[str, object]]:
    return [{"source_path": "old.md", "reason": "deleted"}]
