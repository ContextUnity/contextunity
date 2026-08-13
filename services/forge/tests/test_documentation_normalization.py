from __future__ import annotations

import asyncio
import hashlib
import inspect
import uuid
from pathlib import Path

import pytest
from contextunity.core.cell_source import CellSourceCommand, CellSourceResult

from contextunity.forge.documentation import models, normalization, normalization_contract, refresh
from contextunity.forge.documentation.models import (
    DOCUMENTATION_NORMALIZATION_PROFILE_ID,
    DOCUMENTATION_NORMALIZATION_PROFILE_VERSION,
)
from contextunity.forge.documentation.normalization import normalize_document_records
from contextunity.forge.documentation.sources import discover_docs


def _record_keys(path: str, content: str) -> list[str]:
    raw = content.encode("utf-8")
    revision = hashlib.sha256(raw).hexdigest()
    return [
        record.record_key
        for record in normalize_document_records(
            source_path=path,
            raw=raw,
            input_revision=revision,
            document_key=f"forge:workspace-1:{path}",
        )
    ]


def test_profile_constants_share_the_lowest_owner_and_public_signature() -> None:
    assert models.__dict__["DOCUMENTATION_NORMALIZATION_PROFILE_ID"] is (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID
    )
    assert models.__dict__["DOCUMENTATION_NORMALIZATION_PROFILE_VERSION"] is (
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION
    )
    assert normalization_contract.DOCUMENTATION_NORMALIZATION_PROFILE_ID is (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID
    )
    assert normalization_contract.DOCUMENTATION_NORMALIZATION_PROFILE_VERSION is (
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION
    )
    assert (
        DOCUMENTATION_NORMALIZATION_PROFILE_ID
        is normalization.DOCUMENTATION_NORMALIZATION_PROFILE_ID
    )
    assert (
        DOCUMENTATION_NORMALIZATION_PROFILE_VERSION
        is normalization.DOCUMENTATION_NORMALIZATION_PROFILE_VERSION
    )
    assert (
        inspect.signature(normalization.normalize_document_records).return_annotation
        == "tuple[CellSourceRecord, ...]"
    )


@pytest.mark.parametrize(
    ("path", "content", "expected"),
    [
        (
            "packages/core/protos/brain.proto",
            "service Brain {\n  rpc Search (Request) returns (Response);\n}\n",
            ["proto:Brain", "proto:Brain.Search"],
        ),
        (
            "config/settings.yaml",
            "forge:\n  docs:\n    enabled: true\n",
            ["config:forge", "config:forge.docs", "config:forge.docs.enabled"],
        ),
        (
            "services/forge/config.py",
            "class ForgeSettings:\n    docs_root: str = 'docs'\n\n# [DOC:refresh] Refresh docs.\n",
            ["api:line:4", "config:ForgeSettings.docs_root"],
        ),
        ("docs/runbooks/deploy.md", "# Deploy\nRun it.\n", ["runbook:deploy"]),
        ("docs/guide.md", "# Guide\nIntro.\n\n## Use\nRun.\n", ["markdown:1", "markdown:2"]),
    ],
)
def test_private_extractors_build_closed_generic_record_sets(
    path: str,
    content: str,
    expected: list[str],
) -> None:
    assert _record_keys(path, content) == expected


def test_proto_normalization_keeps_multiline_rpc_inside_its_service() -> None:
    content = """service Brain {
  rpc Search (
    SearchRequest
  ) returns (
    SearchResponse
  );
}

service Worker {
  rpc Run (RunRequest) returns (RunResponse);
}
"""

    assert _record_keys("packages/core/protos/brain.proto", content) == [
        "proto:Brain",
        "proto:Brain.Search",
        "proto:Worker",
        "proto:Worker.Run",
    ]


def test_proto_normalization_ignores_comment_braces_and_rejects_malformed_rpc() -> None:
    valid = """service Brain {
  // A brace in a comment does not close the service: }
  rpc Search (stream SearchRequest) returns (stream SearchResponse);
}
"""
    assert _record_keys("packages/core/protos/brain.proto", valid) == [
        "proto:Brain",
        "proto:Brain.Search",
    ]

    malformed = b"service Brain {\n  rpc Search (Request) returns Response;\n}\n"
    with pytest.raises(ValueError, match="invalid_proto_rpc_declaration"):
        normalize_document_records(
            source_path="packages/core/protos/brain.proto",
            raw=malformed,
            input_revision=hashlib.sha256(malformed).hexdigest(),
            document_key="forge:workspace-1:packages/core/protos/brain.proto",
        )


@pytest.mark.parametrize(
    "path",
    [
        "docs/guides/runbooks/deploy.md",
        "services/forge/runbooks/deploy.md",
        "tests/runbooks-note.md",
    ],
)
def test_runbook_lookalike_paths_remain_markdown(path: str) -> None:
    assert _record_keys(path, "# Deploy\nRun it.\n") == ["markdown:1"]


def test_service_discovery_walks_the_registered_service_root(tmp_path: Path) -> None:
    service_root = tmp_path / "packages" / "core"
    service_root.mkdir(parents=True)
    service_root.joinpath("AGENTS.md").write_text("# Core\n", encoding="utf-8")
    service_root.joinpath("config.py").write_text("VALUE = 1\n", encoding="utf-8")
    service_root.joinpath("ignored.txt").write_text("ignored\n", encoding="utf-8")

    discovered = discover_docs(
        workspace_path=tmp_path,
        monorepo_path=tmp_path,
        librarian_roots=("docs",),
        service_filter="contextunity.core",
    )

    assert [doc["rel_path"] for doc in discovered] == [
        "packages/core/AGENTS.md",
        "packages/core/config.py",
    ]


def test_private_normalization_does_not_cross_the_generic_record_boundary() -> None:
    raw = b"# Guide\r\nText.\r\n"
    revision = hashlib.sha256(raw).hexdigest()
    (record,) = normalize_document_records(
        source_path="docs/guide.md",
        raw=raw,
        input_revision=revision,
        document_key="forge:workspace-1:docs/guide.md",
    )

    assert "adapter_detail" not in record.model_dump(mode="json")
    assert record.search_text == "# Guide\nText.\n"
    assert record.presentation.kind == "documentation"
    assert record.presentation.source_path == "docs/guide.md"
    assert record.presentation.symbol


def test_discovery_admits_closed_extensions_and_rejects_explicit_unsupported_file(
    tmp_path: Path,
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    for name in ("a.md", "b.py", "c.proto", "d.yaml", "e.yml", "ignored.txt"):
        docs.joinpath(name).write_text("value", encoding="utf-8")

    discovered = discover_docs(
        workspace_path=tmp_path,
        monorepo_path=tmp_path,
        librarian_roots=("docs",),
    )
    assert [doc["rel_path"] for doc in discovered] == [
        "docs/a.md",
        "docs/b.py",
        "docs/c.proto",
        "docs/d.yaml",
        "docs/e.yml",
    ]
    with pytest.raises(ValueError, match="Unsupported"):
        discover_docs(
            workspace_path=tmp_path,
            monorepo_path=tmp_path,
            librarian_roots=("docs",),
            paths=["docs/ignored.txt"],
        )


class _CapturingBrain:
    def __init__(self) -> None:
        self.command: CellSourceCommand | None = None

    async def ingest_document(self, *, command: CellSourceCommand) -> CellSourceResult:
        self.command = command
        return CellSourceResult(
            outcome="created",
            source_id=uuid.UUID("11111111-1111-4111-8111-111111111111"),
            revision_id=uuid.UUID("22222222-2222-4222-8222-222222222222"),
            previous_revision_id=None,
            state="active",
            record_count=len(command.records),
            embedding_jobs_queued=len(command.records),
        )


def test_admitted_source_reaches_brain_only_as_one_complete_generic_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "docs" / "guide.md"
    source.parent.mkdir()
    source.write_bytes(b"# Guide\nText.\n")
    revision = hashlib.sha256(source.read_bytes()).hexdigest()
    brain = _CapturingBrain()
    monkeypatch.setattr(normalization, "DOCUMENTATION_NORMALIZATION_PROFILE_ID", "cli-review")
    monkeypatch.setattr(normalization, "DOCUMENTATION_NORMALIZATION_PROFILE_VERSION", "9.9.9")

    result = asyncio.run(
        refresh.ingest_discovered_document(
            doc={
                "service": "contextunity",
                "source_group": "contextunity.docs",
                "rel_path": "docs/guide.md",
                "path": str(source),
            },
            brain=brain,
            tenant="_doc",
            workspace_id="workspace-1",
            workspace_root=tmp_path,
            max_file_bytes=1024,
            input_revision=revision,
            operation_id=uuid.UUID("33333333-3333-4333-8333-333333333333"),
            expected_revision_id=None,
            reactivate_deleted=False,
        )
    )

    assert result.outcome == "created"
    assert brain.command is not None
    assert brain.command.source.source_path == "docs/guide.md"
    assert brain.command.scope_path == "workspace.workspace_1"
    assert brain.command.normalization_profile.profile_id == "cli-review"
    assert brain.command.normalization_profile.profile_version == "9.9.9"
    assert [record.record_key for record in brain.command.records] == ["markdown:1"]
