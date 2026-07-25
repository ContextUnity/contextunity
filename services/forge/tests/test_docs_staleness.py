"""Documentation staleness boundary tests."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.types import ContextUnitPayload

from contextunity.forge.lab.mcp.tools.docs_staleness import StaleDocResult


class _Brain:
    async def query_all_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        return [
            {
                "cell_kind": "documentation",
                "source_type": "documentation",
                "metadata": {
                    "source_path": "../outside.txt",
                    "file_hash": "sha256:stored",
                },
            }
        ]

    async def close(self) -> None:
        return None


class _FailingBrain:
    async def query_all_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        raise RuntimeError("brain unavailable")


class _WriteBrain:
    token = SimpleNamespace(user_id="local-operator")

    async def query_all_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        return []

    async def upsert_cell(self, **_kwargs: object) -> None:
        raise AssertionError("oversized files must be rejected before Brain writes")


class _IndexBrain:
    def __init__(self) -> None:
        self.enqueued: list[tuple[str, str]] = []
        self.upserts: list[dict[str, object]] = []

    async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
        return []

    async def upsert_cell(self, **kwargs: object) -> ContextUnitPayload:
        self.upserts.append(kwargs)
        return {"id": kwargs["cell_id"], "content_hash": kwargs["content_hash"]}

    async def enqueue_cell_embedding(
        self, *, tenant_id: str, cell_id: str, content_hash: str
    ) -> ContextUnitPayload:
        assert tenant_id == "_doc"
        self.enqueued.append((cell_id, content_hash))
        return {"status": "pending"}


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
        lambda: SimpleNamespace(
            monorepo_path=root,
            workspace_path=tmp_path,
            brain_tenant="_doc",
        ),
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
async def test_staleness_propagates_brain_failure(tmp_path) -> None:
    from contextunity.forge.lab.mcp.tools.docs_staleness import check_index_staleness

    with pytest.raises(RuntimeError, match="Brain documentation query failed"):
        await check_index_staleness(
            _FailingBrain(),
            tenant="_doc",
            monorepo_path=tmp_path,
            workspace_path=tmp_path,
        )


@pytest.mark.asyncio
async def test_cleanup_stale_fails_closed_without_delete_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:

    from contextunity.forge.lab.mcp.tools import ingestion

    @asynccontextmanager
    async def _brain_context():
        yield _Brain()

    monkeypatch.setattr(ingestion, "open_brain_for_refresh", _brain_context)
    monkeypatch.setattr(ingestion, "_check_staleness_impl", lambda _brain: _async_stale())

    with pytest.raises(ConfigurationError, match="Brain delete contract"):
        await ingestion.cleanup_stale(dry_run=False)


async def _async_stale() -> list[StaleDocResult]:
    return [{"source_path": "old.md", "reason": "deleted"}]


@pytest.mark.asyncio
async def test_refresh_rejects_oversized_document(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.lab.mcp.tools import ingestion
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    root = tmp_path / "contextunity"
    planner = tmp_path / "planner"
    (root / "docs").mkdir(parents=True)
    planner.mkdir()
    (root / "docs" / "large.md").write_text("x" * 11)
    monkeypatch.setattr(
        ingestion,
        "get_config",
        lambda: SimpleNamespace(
            monorepo_path=root,
            workspace_path=tmp_path,
            librarian_roots=(),
            brain_tenant="_doc",
            librarian_max_file_bytes=10,
        ),
    )

    stats = await refresh_discovered_docs(
        docs=ingestion.discover_docs_for_refresh(paths=["contextunity/docs"]),
        force=False,
        brain=_WriteBrain(),
        tenant="_doc",
        max_file_bytes=10,
        workspace_root=root,
    )

    assert stats["errors"] == 1
    assert stats["updated"] == 0
    assert stats["details"] == [
        {
            "source_path": "docs/large.md",
            "status": "rejected",
            "reason": "file_too_large",
            "max_bytes": 10,
        }
    ]


@pytest.mark.asyncio
async def test_refresh_revalidates_secret_like_source_path_before_brain_write(tmp_path) -> None:
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    source = tmp_path / "normal.md"
    source.write_text("normal documentation", encoding="utf-8")
    stats = await refresh_discovered_docs(
        docs=[
            {
                "rel_path": "docs/.hidden/normal.md",
                "path": str(source),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
        force=True,
        brain=_WriteBrain(),
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=tmp_path,
    )

    assert stats["updated"] == 0
    assert stats["errors"] == 1


@pytest.mark.asyncio
async def test_refresh_rejects_private_key_material_before_brain_write(tmp_path) -> None:
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    source = tmp_path / "docs" / "security.md"
    source.parent.mkdir()
    source.write_text(
        "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----",
        encoding="utf-8",
    )
    stats = await refresh_discovered_docs(
        docs=[
            {
                "rel_path": "docs/security.md",
                "path": str(source),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
        force=True,
        brain=_WriteBrain(),
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=tmp_path,
    )

    assert stats["updated"] == 0
    assert stats["errors"] == 1
    assert "secret" not in str(stats["details"]).lower()


@pytest.mark.asyncio
async def test_refresh_enqueues_every_upserted_chunk(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from contextunity.forge.lab.mcp.tools import ingestion
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    root = tmp_path / "contextunity"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "one.md").write_text("## One\n\nUseful documentation.")
    monkeypatch.setattr(
        ingestion,
        "get_config",
        lambda: SimpleNamespace(
            monorepo_path=root,
            workspace_path=tmp_path,
            librarian_roots=(),
            brain_tenant="_doc",
            librarian_max_file_bytes=10_000,
        ),
    )
    brain = _IndexBrain()

    stats = await refresh_discovered_docs(
        docs=ingestion.discover_docs_for_refresh(paths=["contextunity/docs"]),
        force=True,
        brain=brain,
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=root,
    )

    assert stats["enqueued"] == 1
    assert len(brain.enqueued) == 1
    metadata = brain.upserts[0]["metadata"]
    assert isinstance(metadata, dict)
    assert metadata["section"] == "One"


@pytest.mark.asyncio
async def test_refresh_deletes_surplus_deterministic_chunks(tmp_path) -> None:
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs
    from contextunity.forge.lab.mcp.tools.docs_sources import deterministic_chunk_id

    source = tmp_path / "docs" / "shrunk.md"
    source.parent.mkdir()
    source.write_text("## One\n\nShort replacement.", encoding="utf-8")

    class ShrinkBrain(_IndexBrain):
        def __init__(self) -> None:
            super().__init__()
            self.deleted: list[dict[str, str]] = []

        async def query_cells(self, **_kwargs: object) -> list[ContextUnitPayload]:
            return [
                {
                    "id": deterministic_chunk_id("docs/shrunk.md", index),
                    "content_hash": f"old-{index}",
                    "metadata": {"source_path": "docs/shrunk.md", "chunk_index": index},
                }
                for index in range(3)
            ]

        async def delete_documentation_cells(
            self, *, tenant_id: str, targets: list[dict[str, str]]
        ) -> ContextUnitPayload:
            assert tenant_id == "_doc"
            self.deleted.extend(targets)
            return {"status": "deleted", "deleted_count": len(targets)}

    brain = ShrinkBrain()
    stats = await refresh_discovered_docs(
        docs=[
            {
                "rel_path": "docs/shrunk.md",
                "path": str(source),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
        force=True,
        brain=brain,
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=tmp_path,
    )

    assert stats["errors"] == 0
    assert [target["cell_id"] for target in brain.deleted] == [
        deterministic_chunk_id("docs/shrunk.md", 1),
        deterministic_chunk_id("docs/shrunk.md", 2),
    ]


@pytest.mark.asyncio
async def test_refresh_revision_uses_exact_crlf_source_bytes(tmp_path) -> None:
    """Worker and ingestion agree on the exact queued file revision."""
    import hashlib

    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    source = tmp_path / "docs" / "crlf.md"
    source.parent.mkdir()
    raw_content = b"## One\r\n\r\nUseful documentation.\r\n"
    source.write_bytes(raw_content)
    brain = _IndexBrain()

    stats = await refresh_discovered_docs(
        docs=[
            {
                "rel_path": "docs/crlf.md",
                "path": str(source),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
        force=True,
        brain=brain,
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=tmp_path,
        expected_revision=hashlib.sha256(raw_content).hexdigest(),
    )

    assert stats["errors"] == 0
    assert stats["updated"] == 1
    assert len(brain.enqueued) == 1


@pytest.mark.asyncio
async def test_refresh_rejects_parent_symlink_substitution(tmp_path: Path) -> None:
    from contextunity.forge.lab.mcp.tools.docs_refresh import refresh_discovered_docs

    workspace = tmp_path / "workspace"
    outside = tmp_path / "outside"
    workspace.mkdir()
    outside.mkdir()
    (outside / "escaped.md").write_text("## Outside\n\nMust not be read.", encoding="utf-8")
    (workspace / "docs").symlink_to(outside, target_is_directory=True)
    brain = _IndexBrain()

    stats = await refresh_discovered_docs(
        docs=[
            {
                "rel_path": "docs/escaped.md",
                "path": str(workspace / "docs" / "escaped.md"),
                "service": "contextunity.docs",
                "doc_type": "documentation",
            }
        ],
        force=True,
        brain=brain,
        tenant="_doc",
        max_file_bytes=10_000,
        workspace_root=workspace,
    )

    assert stats["errors"] == 1
    assert stats["details"] == [
        {
            "source_path": "docs/escaped.md",
            "status": "rejected",
            "reason": "invalid_source_path",
        }
    ]
    assert brain.enqueued == []
