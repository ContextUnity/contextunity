"""Worker command behavior tests."""

from __future__ import annotations

from unittest.mock import AsyncMock

from contextunity.worker.cli import app
from contextunity.worker.config import reset_config
from contextunity.worker.jobs.embedding_enrichment_contracts import (
    EmbeddingEnrichmentResult,
    EmbeddingEnrichmentWorkflowRequest,
)
from typer.testing import CliRunner


def test_embedding_command_runs_local_consume_runtime(monkeypatch) -> None:
    """The local command invokes the shared runtime without a Temporal server."""
    expected = EmbeddingEnrichmentResult(status="completed", tenant_id="tenant-a", ready=1)
    run = AsyncMock(return_value=expected)
    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.run_embedding_enrichment",
        run,
    )
    monkeypatch.setattr(
        "contextunity.worker.jobs.embedding_enrichment_runtime.workflow_request_for_tenant",
        lambda tenant_id: EmbeddingEnrichmentWorkflowRequest(
            tenant_id=tenant_id,
            max_attempts=3,
            initial_backoff_seconds=1.0,
        ),
    )

    result = CliRunner().invoke(app, ["embedding-enrichment", "--tenant", "tenant-a"])

    assert result.exit_code == 0, result.output
    run.assert_awaited_once()
    assert run.await_args.args[0].tenant_id == "tenant-a"
    assert '"ready": 1' in result.output


def test_embedding_command_rejects_retry_policy_override() -> None:
    """Retry timing is operator-owned and cannot be changed from the command line."""
    result = CliRunner().invoke(
        app,
        ["embedding-enrichment", "--tenant", "tenant-a", "--max-attempts", "9"],
    )

    assert result.exit_code != 0


def test_embedding_command_requires_explicit_tenant_for_multi_tenant_worker(monkeypatch) -> None:
    monkeypatch.setenv("WORKER_TENANTS", "tenant-a,tenant-b")
    reset_config()

    result = CliRunner().invoke(app, ["embedding-enrichment"])

    assert result.exit_code != 0
    assert "multiple entries" in result.output
