"""Graph schema is installed only through the Brain v1 baseline."""

from __future__ import annotations

from pathlib import Path

from contextunity.brain.storage.postgres.schema import build_schema_sql


def test_graph_aggregate_belongs_to_the_single_v1_baseline() -> None:
    versions = Path(__file__).resolve().parents[2] / "migrations" / "versions"
    baseline = (versions / "0001_brain_v1_baseline.py").read_text(encoding="utf-8")
    schema = "\n".join(build_schema_sql(vector_dim=8))

    assert "build_schema_sql" in baseline
    assert "graph_enrichment_jobs" in schema
    assert "graph_enrichment_batches" in schema
    assert "graph_enrichment_batch_edges" in schema
