"""Documentation CLI tenant-boundary tests."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import pytest
import typer
from contextunity.cli.commands import docs
from contextunity.cli.commands.docs import _require_documentation_tenant, docs_app
from typer.testing import CliRunner


def test_canonical_repository_path_normalizes_equivalent_spellings(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    repository = tmp_path / "repo"
    repository.mkdir()
    (repository / ".git").mkdir()
    source = repository / "docs" / "example.md"
    source.parent.mkdir()
    source.write_text("content", encoding="utf-8")
    symlink = repository / "alias.md"
    symlink.symlink_to(source)
    monkeypatch.chdir(repository)

    absolute = docs._canonical_repository_path(source)
    relative = docs._canonical_repository_path(source.relative_to(repository))
    through_symlink = docs._canonical_repository_path(symlink)

    assert absolute == relative == through_symlink == (source, "docs/example.md")


def test_canonical_repository_path_rejects_source_outside_git() -> None:
    directory = Path(tempfile.mkdtemp(dir="/var/tmp"))
    try:
        source = directory / "outside.md"
        source.write_text("content", encoding="utf-8")
        with pytest.raises(typer.BadParameter, match="inside a Git repository"):
            docs._canonical_repository_path(source)
    finally:
        shutil.rmtree(directory)


def test_documentation_operations_require_exact_doc_tenant() -> None:
    _require_documentation_tenant("_doc")
    with pytest.raises(typer.BadParameter, match="require --tenant _doc"):
        _require_documentation_tenant("customer")
    with pytest.raises(typer.BadParameter, match="require --tenant _doc"):
        _require_documentation_tenant("_test")


@pytest.mark.parametrize(
    "arguments",
    [
        ["generate", "--tenant", "customer"],
        ["parse", "--tenant", "customer"],
        ["search", "query", "--tenant", "customer"],
        ["stats", "--tenant", "customer"],
        ["embed", "--tenant", "customer"],
        ["verify-embeddings", "--tenant", "customer"],
    ],
)
def test_every_documentation_command_rejects_non_doc_tenant(arguments: list[str]) -> None:
    result = CliRunner().invoke(docs_app, arguments)
    assert result.exit_code != 0
    assert "documentation operations require --tenant _doc" in result.output


@pytest.mark.asyncio
async def test_cli_upsert_uses_stable_identity_and_canonical_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    class _Brain:
        async def query_all_cells(self, **_kwargs: object) -> list[dict[str, object]]:
            return []

        async def upsert_cell(self, **kwargs: object) -> dict[str, object]:
            calls.append(kwargs)
            return {"id": kwargs["cell_id"]}

        async def close(self) -> None:
            return None

    class _Client:
        def brain(self) -> _Brain:
            return _Brain()

    monkeypatch.setattr(docs, "_client", lambda **_kwargs: _Client())
    records = [
        docs._Document(
            content=content,
            source_path="docs/example.md",
            document_type="guide",
            source_hash=source_hash,
            symbol="Overview",
            metadata={},
        )
        for content, source_hash in (("first", "hash-one"), ("second", "hash-two"))
    ]

    for record in records:
        await docs._upsert_documents(
            [record],
            tenant="_doc",
            profile="default",
            url=None,
            token=None,
        )

    assert calls[0]["cell_id"] == calls[1]["cell_id"]
    assert calls[0]["content_hash"] != calls[1]["content_hash"]
    assert calls[0]["metadata"] == {
        "doc_type": "guide",
        "source_path": "docs/example.md",
        "symbol": "Overview",
        "source_hash": "hash-one",
        "documentation_visibility": "internal",
    }


@pytest.mark.asyncio
async def test_cli_reuses_legacy_document_identity_before_canonical_upsert(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[dict[str, object]] = []

    class _Brain:
        async def query_all_cells(self, **_kwargs: object) -> list[dict[str, object]]:
            return [
                {
                    "id": "legacy-id",
                    "content_hash": "sha256:legacy-hash",
                    "metadata": {"symbol": "Overview", "source_hash": "legacy-hash"},
                }
            ]

        async def upsert_cell(self, **kwargs: object) -> dict[str, object]:
            calls.append(kwargs)
            return {"id": kwargs["cell_id"]}

        async def close(self) -> None:
            return None

    class _Client:
        def brain(self) -> _Brain:
            return _Brain()

    monkeypatch.setattr(docs, "_client", lambda **_kwargs: _Client())
    await docs._upsert_documents(
        [
            docs._Document(
                content="legacy content",
                source_path="docs/example.md",
                document_type="guide",
                source_hash="legacy-hash",
                symbol="Overview",
                metadata={},
            )
        ],
        tenant="_doc",
        profile="default",
        url=None,
        token=None,
    )

    assert calls[0]["cell_id"] == "legacy-id"
