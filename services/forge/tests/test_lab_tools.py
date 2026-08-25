"""Tests for active Forge documentation and MCP contracts."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from contextunity.forge.documentation.sources import chunk_markdown, discover_docs, sha256_text
from contextunity.forge.lab.mcp.tools.ingestion import discover_docs_for_refresh

_chunk_markdown = chunk_markdown
_sha256 = sha256_text

# ── SHA-256 helpers ────────────────────────────────────────────────────────────


class TestSha256:
    def test_deterministic(self) -> None:
        assert _sha256("hello") == _sha256("hello")

    def test_different_inputs(self) -> None:
        assert _sha256("a") != _sha256("b")

    def test_returns_hex(self) -> None:
        result = _sha256("test")
        assert len(result) == 64
        assert all(c in "0123456789abcdef" for c in result)

    def test_retired_reference_path_has_no_component_identity(self, tmp_path: Path) -> None:
        retired_directory = "docs/reference/" + "api"
        retired = tmp_path / retired_directory / "services-brain.md"
        retired.parent.mkdir(parents=True)
        retired.write_text("retired\n", encoding="utf-8")

        discovered = discover_docs(
            workspace_path=tmp_path,
            monorepo_path=tmp_path,
            librarian_roots=(),
            paths=[retired_directory],
        )

        assert discovered[0]["service"] == "contextunity"


# ── Markdown chunker ───────────────────────────────────────────────────────────


class TestChunkMarkdown:
    def test_empty_text(self) -> None:
        chunks = _chunk_markdown("")
        assert chunks == []

    def test_simple_sections(self) -> None:
        text = """# Title

Intro paragraph with enough text to be meaningful on its own so it does not merge.

## Section One

Content of section one with enough detail to stand on its own as a chunk.

## Section Two

Content of section two with enough detail to stand on its own as a chunk.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 2

        all_content = " ".join(c["content"] for c in chunks)
        assert "Section One" in all_content
        assert "Section Two" in all_content

    def test_nested_subsections(self) -> None:
        text = """## Main Section

Intro.

### Sub One

Sub one content.

### Sub Two

Sub two content.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1

        all_text = " ".join(c["content"] for c in chunks)
        assert "Sub one content" in all_text
        assert "Sub two content" in all_text

    def test_large_section_splits(self) -> None:
        """A very large section should be split further."""
        big_content = "Word " * 500  # ~2500 chars
        text = f"""## Big Section

{big_content}
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk["section"].startswith("Big Section")

    def test_oversized_single_paragraph_is_split_without_loss(self) -> None:
        paragraph = "x" * 4_200
        chunks = _chunk_markdown(paragraph)

        assert chunks
        assert all(len(chunk["content"]) <= 4_096 for chunk in chunks)
        assert "".join(chunk["content"] for chunk in chunks) == paragraph

    def test_split_boundary_delimiter_never_exceeds_chunk_limit(self) -> None:
        paragraph = ("x" * 4_096) + "\nrest"

        chunks = _chunk_markdown(paragraph)

        assert "".join(chunk["content"] for chunk in chunks) == paragraph
        assert all(len(chunk["content"]) <= 4_096 for chunk in chunks)

    def test_oversized_paragraph_prefers_complete_lines_then_words(self) -> None:
        lines = [f"line {index} " + ("word " * 500) + "end\n" for index in range(4)]
        paragraph = "".join(lines)

        chunks = _chunk_markdown(paragraph)
        contents = [chunk["content"] for chunk in chunks]

        assert "".join(contents) == paragraph
        assert all(len(content) <= 4_096 for content in contents)
        assert all(content.endswith(("\n", " ", "end")) for content in contents)
        assert all(not content.endswith("wor") for content in contents)

    def test_preserves_whitespace_and_indented_markdown_exactly(self) -> None:
        text = "  preamble  \n\n    indented code  \n\n## Section\ncontent  \n"

        chunks = _chunk_markdown(text)

        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_does_not_merge_small_chunks_across_sections(self) -> None:
        text = "## First\nA\n## Second\nB\n"

        chunks = _chunk_markdown(text)

        assert [chunk["section"] for chunk in chunks] == ["First", "Second"]
        assert "".join(chunk["content"] for chunk in chunks) == text

    def test_preserves_code_blocks(self) -> None:
        text = """## Code Example

```python
def hello():
    print("world")
```

Some text after code.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) >= 1
        combined = "\n".join(c["content"] for c in chunks)
        assert "def hello():" in combined

    def test_chunk_metadata(self) -> None:
        text = """## Architecture

Some content here.
"""
        chunks = _chunk_markdown(text)
        assert len(chunks) == 1
        assert chunks[0]["section"] == "Architecture"
        assert "Some content here" in chunks[0]["content"]


# ── Doc discovery ──────────────────────────────────────────────────────────────


class TestDiscoverDocs:
    def test_discovers_agents_md(self) -> None:
        """Should find at least some AGENTS.md in the real monorepo."""
        from contextunity.forge.config import get_config

        config = get_config()
        agents_path = (config.monorepo_path / "AGENTS.md").relative_to(config.workspace_path)
        docs = discover_docs_for_refresh(paths=[agents_path.as_posix()])
        assert len(docs) >= 1, f"Expected >=1 docs, got {len(docs)}: {docs}"

        assert docs[0]["rel_path"].endswith("AGENTS.md")

    def test_filter_by_service(self) -> None:
        docs = discover_docs_for_refresh("contextunity.core")
        if docs:
            assert all(doc["service"] == "core" for doc in docs)
            assert all(doc["rel_path"].startswith("packages/core/") for doc in docs)
            assert any(doc["rel_path"].endswith("AGENTS.md") for doc in docs)
            assert any(doc["rel_path"].endswith(".py") for doc in docs)

    def test_nonexistent_service(self) -> None:
        docs = discover_docs_for_refresh("nonexistent")
        assert docs == []

    def test_document_worker_uses_bounded_forge_service_token(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core import ContextToken
        from contextunity.core.permissions import brain_caller_permissions
        from contextunity.core.tokens import ProjectBound

        from contextunity.forge.documentation import service

        monkeypatch.setattr(
            service,
            "get_config",
            lambda: SimpleNamespace(
                project_id="contextforge",
                brain_url="localhost:50051",
                local_mode=False,
            ),
        )
        token = ContextToken(
            token_id="forge-docs-worker",
            project_binding=ProjectBound("contextforge"),
            permissions=brain_caller_permissions("forge_docs_writer"),
            allowed_tenants=("_doc",),
        )
        monkeypatch.setattr(service, "read_credential", lambda _name: "signed-service-bearer")
        monkeypatch.setattr(
            service,
            "resolve_context_token_from_bearer",
            lambda _bearer, _config: token,
        )

        async def inspect_token() -> None:
            async with service.open_brain_for_refresh() as brain:
                assert isinstance(brain.token, ContextToken)
                assert brain.token.allowed_tenants == ("_doc",)
                assert brain.token.permissions == brain_caller_permissions("forge_docs_writer")
                assert brain.token.user_id is None

        asyncio.run(inspect_token())

    def test_local_document_worker_accepts_bounded_platform_service_token(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core import ContextToken
        from contextunity.core.permissions import brain_caller_permissions
        from contextunity.core.tokens import PlatformBound

        from contextunity.forge.documentation import service

        monkeypatch.setattr(
            service,
            "get_config",
            lambda: SimpleNamespace(
                project_id="contextforge",
                brain_url="localhost:50051",
                local_mode=True,
            ),
        )
        token = ContextToken(
            token_id="local-forge-docs-worker",
            project_binding=PlatformBound(),
            permissions=brain_caller_permissions("forge_docs_writer"),
            allowed_tenants=("_doc",),
            agent_id="local:forge-docs-worker",
        )
        monkeypatch.setattr(service, "read_credential", lambda _name: "local-service-bearer")
        monkeypatch.setattr(service, "parse_token_string", lambda _bearer: token)
        monkeypatch.setattr(
            service,
            "resolve_context_token_from_bearer",
            lambda _bearer, _config: token,
        )

        async def inspect_token() -> None:
            async with service.open_brain_for_refresh() as brain:
                assert brain.token == token

        asyncio.run(inspect_token())

    def test_document_worker_rejects_missing_or_broad_service_credential(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core import ContextToken
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.permissions import Permissions, brain_caller_permissions
        from contextunity.core.tokens import ProjectBound

        from contextunity.forge.documentation import service

        config = SimpleNamespace(
            project_id="contextforge",
            brain_url="localhost:50051",
            local_mode=False,
        )
        monkeypatch.setattr(service, "get_config", lambda: config)

        async def open_client() -> None:
            async with service.open_brain_for_refresh():
                pytest.fail("invalid service authority must not open Brain")

        monkeypatch.setattr(service, "read_credential", lambda _name: "")
        with pytest.raises(ConfigurationError, match="requires"):
            asyncio.run(open_client())

        broad = ContextToken(
            token_id="forge-docs-worker",
            project_binding=ProjectBound("contextforge"),
            permissions=(
                *brain_caller_permissions("forge_docs_writer"),
                Permissions.WORKER_EXECUTE,
            ),
            allowed_tenants=("_doc",),
        )
        monkeypatch.setattr(service, "read_credential", lambda _name: "signed-service-bearer")
        monkeypatch.setattr(
            service,
            "resolve_context_token_from_bearer",
            lambda _bearer, _config: broad,
        )
        with pytest.raises(ConfigurationError, match="exceeds or misses"):
            asyncio.run(open_client())

    def test_local_document_worker_rejects_wrong_agent_identity(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.core import ContextToken
        from contextunity.core.exceptions import ConfigurationError
        from contextunity.core.permissions import brain_caller_permissions
        from contextunity.core.tokens import PlatformBound

        from contextunity.forge.documentation import service

        monkeypatch.setattr(
            service,
            "get_config",
            lambda: SimpleNamespace(
                project_id="contextforge", brain_url="localhost:50051", local_mode=True
            ),
        )
        token = ContextToken(
            token_id="wrong-local-forge-docs-agent",
            project_binding=PlatformBound(),
            permissions=brain_caller_permissions("forge_docs_writer"),
            allowed_tenants=("_doc",),
            agent_id="local:operator",
        )
        monkeypatch.setattr(service, "read_credential", lambda _name: "local-service-bearer")
        monkeypatch.setattr(service, "parse_token_string", lambda _bearer: token)

        async def open_client() -> None:
            async with service.open_brain_for_refresh():
                pytest.fail("wrong local agent identity must not open Brain")

        with pytest.raises(ConfigurationError, match="exceeds or misses"):
            asyncio.run(open_client())

    def test_discovers_platform_docs_and_rejects_planner(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Forge indexes platform docs while Planner remains MemPalace-owned."""
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        planner = tmp_path / "planner"
        (monorepo / "docs" / "architecture").mkdir(parents=True)
        (monorepo / "docs" / "contextunity-llm-context").mkdir(parents=True)
        (planner / "roadmap").mkdir(parents=True)
        (planner / ".hidden").mkdir(parents=True)
        (planner / "web" / "node_modules" / "dependency").mkdir(parents=True)
        (monorepo / "AGENTS.md").write_text("root rules")
        (monorepo / "docs" / "architecture" / "brain.md").write_text("brain docs")
        (monorepo / "docs" / "contextunity-llm-context" / "01_docs.md").write_text(
            "generated aggregate"
        )
        (planner / "AGENTS.md").write_text("planner rules")
        (planner / "roadmap" / "00_OVERVIEW.md").write_text("roadmap")
        (planner / ".hidden" / "internal.md").write_text("hidden")
        (planner / "web" / "node_modules" / "dependency" / "README.md").write_text("vendor")

        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        discovered = ingestion.discover_docs_for_refresh(
            paths=[
                "contextunity/AGENTS.md",
                "contextunity/docs",
                "planner/AGENTS.md",
                "planner/roadmap",
            ]
        )
        by_path = {doc["rel_path"]: doc for doc in discovered}

        assert by_path["AGENTS.md"]["service"] == "contextunity"
        assert by_path["AGENTS.md"]["source_group"] == "contextunity.workspace"
        assert by_path["docs/architecture/brain.md"]["service"] == "contextunity"
        assert by_path["docs/architecture/brain.md"]["source_group"] == "contextunity.docs"
        assert "planner/AGENTS.md" not in by_path
        assert "planner/roadmap/00_OVERVIEW.md" not in by_path
        assert not any("node_modules" in path for path in by_path)
        assert not any(".hidden" in path for path in by_path)
        assert not any("contextunity-llm-context" in path for path in by_path)

    def test_shared_docs_reject_user_bound_operator(self) -> None:
        """Shared `_doc` data must never be written into a user namespace."""
        brain = SimpleNamespace(token=SimpleNamespace(user_id="local-operator"))
        from contextunity.core.exceptions import ConfigurationError

        from contextunity.forge.lab.brain_client import require_system_operator

        with pytest.raises(ConfigurationError, match="without user_id"):
            require_system_operator(brain)

    def test_discovery_rejects_secret_like_markdown(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        secret_dir = monorepo / "docs" / "secrets"
        secret_dir.mkdir(parents=True)
        (secret_dir / "credentials.md").write_text(
            "-----BEGIN PRIVATE KEY-----\nsecret\n-----END PRIVATE KEY-----",
            encoding="utf-8",
        )
        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        assert ingestion.discover_docs_for_refresh(paths=["contextunity/docs"]) == []

    def test_discovery_bounds_non_markdown_traversal(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.forge.documentation import sources
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        docs = monorepo / "docs"
        docs.mkdir(parents=True)
        for index in range(6):
            (docs / f"entry-{index}.txt").write_text("not markdown", encoding="utf-8")
        monkeypatch.setattr(sources, "MAX_DISCOVERY_ENTRIES", 5)
        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        with pytest.raises(ValueError, match="entry budget"):
            ingestion.discover_docs_for_refresh(paths=["contextunity/docs"])

    def test_discovery_rejects_symlinks(self, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
        """Documentation discovery must not follow a symlink outside an allowlisted root."""
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        planner = tmp_path / "planner"
        (monorepo / "docs").mkdir(parents=True)
        planner.mkdir()
        outside = tmp_path / "secret.md"
        outside.write_text("secret")
        (monorepo / "docs" / "linked.md").symlink_to(outside)
        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        assert ingestion.discover_docs_for_refresh(paths=["contextunity/docs/linked.md"]) == []

    def test_discovery_rejects_intermediate_symlink_within_workspace(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        docs = monorepo / "docs"
        target = monorepo / "services" / "forge"
        docs.mkdir(parents=True)
        target.mkdir(parents=True)
        (target / "AGENTS.md").write_text("forge rules", encoding="utf-8")
        (docs / "linked").symlink_to(target, target_is_directory=True)
        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        assert (
            ingestion.discover_docs_for_refresh(paths=["contextunity/docs/linked/AGENTS.md"]) == []
        )

    def test_service_discovery_rejects_symlinked_ancestor(
        self, tmp_path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from contextunity.forge.lab.mcp.tools import ingestion

        monorepo = tmp_path / "contextunity"
        actual_services = monorepo / "actual-services"
        forge = actual_services / "forge"
        forge.mkdir(parents=True)
        (forge / "AGENTS.md").write_text("forge rules", encoding="utf-8")
        (monorepo / "services").symlink_to(actual_services, target_is_directory=True)
        monkeypatch.setattr(
            ingestion,
            "get_config",
            lambda: SimpleNamespace(
                monorepo_path=monorepo,
                workspace_path=tmp_path,
                librarian_roots=(),
            ),
        )

        assert ingestion.discover_docs_for_refresh(service_filter="contextunity.forge") == []

    def test_bounded_source_read_rejects_secret_content_before_revision(self, tmp_path) -> None:
        from contextunity.forge.documentation import sources

        root = tmp_path / "contextunity"
        doc = root / "docs" / "credential.md"
        doc.parent.mkdir(parents=True)
        doc.write_text("api_key=" + ("a" * 32), encoding="utf-8")

        with pytest.raises(ValueError, match="secret_like_content"):
            sources.read_document_source_bytes(
                root,
                "docs/credential.md",
                max_file_bytes=4_096,
            )


@pytest.mark.asyncio
async def test_remote_mcp_exposes_doc_jobs_and_read_only_cell_edge_traversal() -> None:
    """MCP excludes filesystem, subprocess, and CellEdge mutation work."""
    from fastmcp import Client

    from contextunity.forge.auth.mcp import HTTP_TOOL_PERMISSIONS
    from contextunity.forge.mcp.server import mcp

    async with Client(mcp) as client:
        tools = await client.list_tools()

    names = {tool.name for tool in tools}
    assert names == {
        "enqueue_doc_delete",
        "enqueue_doc_refresh",
        "enqueue_doc_rename",
        "get_doc_job_status",
        "traverse_cell_graph",
    }
    assert set(HTTP_TOOL_PERMISSIONS) == names


@pytest.mark.asyncio
async def test_cell_edge_traversal_preserves_typed_and_unexpected_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from uuid import uuid4

    from contextunity.core.cell_edges import TraverseCellGraphInput
    from contextunity.core.exceptions import ConfigurationError
    from contextunity.core.search_cells import SearchScope

    from contextunity.forge.lab.mcp.tools import cell_edges

    request = TraverseCellGraphInput(
        tenant_id="tenant-a",
        entrypoint_ids=(uuid4(),),
        scope=SearchScope(mode="tenant"),
        max_hops=1,
        limit=10,
    )
    typed = ConfigurationError("operator bearer is unavailable")

    def fail_typed(*, label: str) -> None:
        assert label == "cell-edges"
        raise typed

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", fail_typed)
    with pytest.raises(ConfigurationError) as typed_result:
        await cell_edges.traverse_cell_graph(request)
    assert typed_result.value is typed

    unexpected = RuntimeError("programming defect")

    def fail_unexpected(*, label: str) -> None:
        assert label == "cell-edges"
        raise unexpected

    monkeypatch.setattr(cell_edges, "brain_client_from_operator_bearer", fail_unexpected)
    with pytest.raises(RuntimeError) as unexpected_result:
        await cell_edges.traverse_cell_graph(request)
    assert unexpected_result.value is unexpected
