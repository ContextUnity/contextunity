"""Fail-closed public ingestion-report behavior."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.brain.ingestion import IngestionConfig, build_ingestion_report


def test_build_report_rejects_invalid_taxonomy_without_writing_report(
    tmp_path: Path,
) -> None:
    """Invalid optional taxonomy input fails before the report output mutates."""
    report_path = tmp_path / "output" / "_processing" / "report" / "ingestion_report.json"

    for artifact in ('{"categories":', "[]"):
        taxonomy_path = tmp_path / "taxonomy.json"
        _ = taxonomy_path.write_text(artifact, encoding="utf-8")
        config = IngestionConfig.model_validate({"paths": {"assets_folder": tmp_path}})

        with pytest.raises(ValueError):
            build_ingestion_report(config=config)

        assert not report_path.exists()
