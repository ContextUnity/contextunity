from __future__ import annotations

from pathlib import Path

from contextunity.cli.main import app
from typer.testing import CliRunner


class _Brain:
    def __init__(self) -> None:
        self.upserts: list[dict[str, object]] = []
        self.queries: list[dict[str, object]] = []
        self.enqueues: list[dict[str, object]] = []

    async def upsert_cell(self, **payload: object) -> dict[str, object]:
        self.upserts.append(payload)
        return {"cell_id": "cell-1", **payload}

    async def query_cells(self, **payload: object) -> list[dict[str, object]]:
        self.queries.append(payload)
        return [
            {
                "id": "cell-1",
                "content_hash": "sha256:one",
                "content": "BrainCell",
                "metadata": {"index_status": "fresh"},
            }
        ]

    async def query_all_cells(self, **payload: object) -> list[dict[str, object]]:
        self.queries.append(payload)
        return [{"id": "cell-1", "content_hash": "sha256:one", "content": "BrainCell", "metadata": {}}]

    async def get_cell_embedding_status(self, **_: object) -> dict[str, object]:
        return {"status": "missing"}

    async def enqueue_cell_embedding(self, **payload: object) -> dict[str, object]:
        self.enqueues.append(payload)
        return {"status": "pending", "accepted": True, "job_id": "job-1"}

    async def admin_get_memory_layer_stats(self, **_: object) -> dict[str, object]:
        return {"cells": {"count": 1}, "source_types": {"documentation": 1}}

    async def close(self) -> None:
        return None


class _Client:
    def __init__(self, brain: _Brain) -> None:
        self._brain = brain

    def brain(self) -> _Brain:
        return self._brain


def test_docs_generate_upserts_documentation_cell(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    source = tmp_path / "api.proto"
    source.write_text("service BrainService {\n}\n", encoding="utf-8")
    brain = _Brain()
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))

    result = CliRunner().invoke(
        app,
        ["docs", "generate", "--from-proto", str(source), "--tenant", "_doc", "--json"],
    )

    assert result.exit_code == 0, result.stdout
    assert brain.upserts[0]["tenant_id"] == "_doc"
    assert brain.upserts[0]["cell_kind"] == "documentation"
    assert brain.upserts[0]["source_type"] == "documentation"
    metadata = brain.upserts[0]["metadata"]
    assert metadata["doc_type"] == "proto_service"
    assert metadata["source_path"] == "api.proto"
    assert "index_status" not in metadata
    assert metadata["source_hash"]


def test_docs_parse_extracts_doc_markers(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    source = tmp_path / "module.py"
    source.write_text("# [DOC:runbook] Restart the service safely\n", encoding="utf-8")
    brain = _Brain()
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))

    result = CliRunner().invoke(
        app,
        ["docs", "parse", "--files", str(source), "--tenant", "_doc", "--json"],
    )

    assert result.exit_code == 0, result.stdout
    assert brain.upserts[0]["content"] == "Restart the service safely"
    assert brain.upserts[0]["metadata"]["doc_type"] == "runbook"


def test_docs_write_failure_emits_redacted_dlq(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    source = tmp_path / "api.proto"
    source.write_text("service BrainService {\n}\n", encoding="utf-8")
    brain = _Brain()

    async def _fail_upsert(**_payload: object) -> dict[str, object]:
        raise ConnectionError("provider unavailable")

    monkeypatch.setattr(brain, "upsert_cell", _fail_upsert)
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))
    monkeypatch.chdir(tmp_path)

    result = CliRunner().invoke(
        app,
        ["docs", "generate", "--from-proto", str(source), "--tenant", "_doc", "--json"],
    )

    assert result.exit_code != 0
    dlq = (tmp_path / ".contextunity/dlq/docs_ingest.jsonl").read_text(encoding="utf-8")
    assert "docs_ingest_failed" in dlq
    assert "Proto service BrainService" not in dlq


def test_docs_search_uses_brain_query(monkeypatch) -> None:
    brain = _Brain()
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))

    result = CliRunner().invoke(app, ["docs", "search", "BrainCell", "--tenant", "_doc", "--json"])

    assert result.exit_code == 0, result.stdout
    assert brain.queries == [
        {
            "tenant_id": "_doc",
            "query_text": "BrainCell",
            "cell_kind": "documentation",
            "source_type": "documentation",
            "limit": 20,
        }
    ]


def test_docs_embed_uses_the_brain_configured_space(monkeypatch) -> None:
    brain = _Brain()
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))

    result = CliRunner().invoke(app, ["docs", "embed", "--tenant", "_doc", "--json"])

    assert result.exit_code == 0, result.stdout
    assert brain.enqueues == [
        {
            "tenant_id": "_doc",
            "cell_id": "cell-1",
            "content_hash": "sha256:one",
        }
    ]


def test_docs_embed_can_filter_to_one_document_source(monkeypatch) -> None:
    brain = _Brain()
    monkeypatch.setattr("contextunity.cli.commands.docs._client", lambda **_: _Client(brain))

    result = CliRunner().invoke(
        app,
        [
            "docs",
            "embed",
            "--tenant",
            "_doc",
            "--source-path",
            "runbooks/embedding.md",
            "--json",
        ],
    )

    assert result.exit_code == 0, result.stdout
    assert brain.queries[0]["metadata_filter"] == {"source_path": "runbooks/embedding.md"}
    assert brain.queries[0]["max_items"] == 10_000


def test_router_validate_rejects_invalid_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "project.yaml"
    manifest.write_text("apiVersion: contextunity/unknown\n", encoding="utf-8")

    result = CliRunner().invoke(app, ["router", "validate", "--manifest", str(manifest)])

    assert result.exit_code != 0
    assert "invalid" in result.stdout.lower() or "error" in result.stdout.lower()


def test_router_model_pool_lists_catalog(monkeypatch, tmp_path: Path) -> None:
    catalog = tmp_path / "models.yml"
    catalog.write_text(
        "version: 1\nmodels:\n  - id: local/fast\n    provider: local\n    input_cost_per_1k: 0\n    output_cost_per_1k: 0\n    latency_class: low\n    context_limit: 1000\n    quality_floor: 0.5\n    allowed_tenants: [demo]\n    allowed_features: [text]\n    capabilities: [chat]\n    policy_class: default\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path))

    result = CliRunner().invoke(app, ["router", "model-pool", "list", "--catalog", str(catalog), "--json"])

    assert result.exit_code == 0, result.stdout
    assert "local/fast" in result.stdout


def test_docs_write_fails_closed_without_operator_token(monkeypatch, tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    source = tmp_path / "config.yaml"
    source.write_text("router:\n  enabled: true\n", encoding="utf-8")
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)

    result = CliRunner().invoke(
        app,
        ["docs", "generate", "--from-config", str(source), "--tenant", "_doc", "--json"],
    )

    assert result.exit_code != 0


def test_docs_read_fails_closed_without_operator_token(monkeypatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)

    result = CliRunner().invoke(app, ["docs", "search", "BrainCell", "--tenant", "_doc", "--json"])

    assert result.exit_code != 0


def test_docs_embed_fails_closed_without_operator_token(monkeypatch) -> None:
    monkeypatch.delenv("CU_TOKEN", raising=False)
    monkeypatch.delenv("CU_FORGE_BOOTSTRAP_BEARER", raising=False)

    result = CliRunner().invoke(app, ["docs", "embed", "--tenant", "_doc", "--json"])

    assert result.exit_code != 0
