"""Lab documentation source-discovery contracts."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from contextunity.core.exceptions import ConfigurationError

from contextunity.forge.config import ForgeConfig
from contextunity.forge.documentation import service as documentation_service
from contextunity.forge.documentation import sources


def _discovery_config(*, monorepo: Path, workspace: Path) -> ForgeConfig:
    return ForgeConfig(
        monorepo_root=str(monorepo),
        workspace_root=str(workspace),
        librarian_roots=(),
    )


class TestDiscoverDocs:
    def test_nonexistent_service(self) -> None:
        assert documentation_service.discover_docs_for_refresh("nonexistent") == []

    def test_service_discovery_walks_the_registered_service_root(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        service_root = monorepo / "packages" / "core"
        service_root.mkdir(parents=True)
        service_root.joinpath("AGENTS.md").write_text("# Core\n", encoding="utf-8")
        service_root.joinpath("config.py").write_text("VALUE = 1\n", encoding="utf-8")
        service_root.joinpath("ignored.txt").write_text("ignored\n", encoding="utf-8")
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        discovered = documentation_service.discover_docs_for_refresh(
            service_filter="contextunity.core"
        )

        assert [doc["rel_path"] for doc in discovered] == [
            "packages/core/AGENTS.md",
            "packages/core/config.py",
        ]

    def test_discovers_platform_docs_and_rejects_planner(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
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
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        discovered = documentation_service.discover_docs_for_refresh(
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

    def test_discovery_rejects_secret_like_markdown(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        secret_dir = monorepo / "docs" / "secrets"
        secret_dir.mkdir(parents=True)
        (secret_dir / "credentials.md").write_text(
            "-----BEGIN PRIVATE KEY-----[REDACTED:Private key block]",
            encoding="utf-8",
        )
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        assert documentation_service.discover_docs_for_refresh(paths=["contextunity/docs"]) == []

    def test_discovery_bounds_non_markdown_traversal(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        docs = monorepo / "docs"
        docs.mkdir(parents=True)
        for index in range(6):
            (docs / f"entry-{index}.txt").write_text("not markdown", encoding="utf-8")
        monkeypatch.setattr(sources, "MAX_DISCOVERY_ENTRIES", 5)
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        with pytest.raises(ValueError, match="entry budget"):
            documentation_service.discover_docs_for_refresh(paths=["contextunity/docs"])

    def test_discovery_rejects_symlinks(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        (monorepo / "docs").mkdir(parents=True)
        outside = tmp_path / "secret.md"
        outside.write_text("secret")
        (monorepo / "docs" / "linked.md").symlink_to(outside)
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        assert (
            documentation_service.discover_docs_for_refresh(paths=["contextunity/docs/linked.md"])
            == []
        )

    def test_discovery_rejects_intermediate_symlink_within_workspace(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        docs = monorepo / "docs"
        target = monorepo / "services" / "forge"
        docs.mkdir(parents=True)
        target.mkdir(parents=True)
        (target / "AGENTS.md").write_text("forge rules", encoding="utf-8")
        (docs / "linked").symlink_to(target, target_is_directory=True)
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        assert (
            documentation_service.discover_docs_for_refresh(
                paths=["contextunity/docs/linked/AGENTS.md"]
            )
            == []
        )

    def test_service_discovery_rejects_symlinked_ancestor(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monorepo = tmp_path / "contextunity"
        actual_services = monorepo / "actual-services"
        forge = actual_services / "forge"
        forge.mkdir(parents=True)
        (forge / "AGENTS.md").write_text("forge rules", encoding="utf-8")
        (monorepo / "services").symlink_to(actual_services, target_is_directory=True)
        config = _discovery_config(monorepo=monorepo, workspace=tmp_path)
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        assert (
            documentation_service.discover_docs_for_refresh(service_filter="contextunity.forge")
            == []
        )

    def test_bounded_source_read_rejects_secret_content_before_revision(
        self, tmp_path: Path
    ) -> None:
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

    def test_bounded_source_read_rejects_oversized_file(self, tmp_path: Path) -> None:
        root = tmp_path / "contextunity"
        doc = root / "docs" / "oversized.md"
        doc.parent.mkdir(parents=True)
        doc.write_bytes(b"12345")

        with pytest.raises(ValueError, match="file_too_large"):
            sources.read_document_source_bytes(root, "docs/oversized.md", max_file_bytes=4)

    def test_bounded_source_read_rejects_invalid_utf8(self, tmp_path: Path) -> None:
        root = tmp_path / "contextunity"
        doc = root / "docs" / "invalid.md"
        doc.parent.mkdir(parents=True)
        doc.write_bytes(b"\xff")

        with pytest.raises(ValueError, match="invalid_document_encoding"):
            sources.read_document_source_bytes(root, "docs/invalid.md", max_file_bytes=4_096)

    def test_bounded_source_read_rejects_fifo(self, tmp_path: Path) -> None:
        root = tmp_path / "contextunity"
        fifo = root / "docs" / "source.md"
        fifo.parent.mkdir(parents=True)
        os.mkfifo(fifo)

        with pytest.raises(ValueError, match="invalid_source_path"):
            sources.read_document_source_bytes(root, "docs/source.md", max_file_bytes=4_096)


class TestDocumentationTenant:
    def test_documentation_tenant_rejects_non_doc_tenant(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        config = ForgeConfig(brain_tenant="not-doc")
        monkeypatch.setattr(documentation_service, "get_config", lambda: config)

        with pytest.raises(ConfigurationError, match="must be _doc"):
            documentation_service.documentation_tenant()
