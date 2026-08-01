"""Fail-closed ingestion report artifact parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from contextunity.brain.ingestion.stages.report import _load_optional_json_object


def test_report_rejects_malformed_taxonomy_artifact(tmp_path: Path) -> None:
    taxonomy_path = tmp_path / "taxonomy.json"
    _ = taxonomy_path.write_text('{"categories":', encoding="utf-8")

    with pytest.raises(ValueError):
        _load_optional_json_object(taxonomy_path)


def test_report_rejects_non_object_taxonomy_artifact(tmp_path: Path) -> None:
    taxonomy_path = tmp_path / "taxonomy.json"
    _ = taxonomy_path.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="JSON object"):
        _load_optional_json_object(taxonomy_path)
