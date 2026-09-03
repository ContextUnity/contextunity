from __future__ import annotations

import json
from pathlib import Path

from contextunity.cli.main import app
from pytest import MonkeyPatch
from typer.testing import CliRunner


def test_router_validate_rejects_invalid_manifest(tmp_path: Path) -> None:
    manifest = tmp_path / "project.yaml"
    manifest.write_text("apiVersion: contextunity/unknown\n", encoding="utf-8")

    result = CliRunner().invoke(app, ["router", "validate", "--manifest", str(manifest)])

    assert result.exit_code != 0
    assert "invalid" in result.stdout.lower() or "error" in result.stdout.lower()


def test_router_model_pool_lists_catalog(monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
    catalog = tmp_path / "models.yml"
    catalog.write_text(
        "version: 1\nmodels:\n  - id: local/fast\n    provider: local\n"
        "    input_cost_per_1k: 0\n    output_cost_per_1k: 0\n"
        "    latency_class: low\n    context_limit: 1000\n    quality_floor: 0.5\n"
        "    allowed_tenants: [demo]\n    allowed_features: [text]\n"
        "    capabilities: [chat]\n    policy_class: default\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(tmp_path))

    result = CliRunner().invoke(
        app,
        ["router", "model-pool", "list", "--catalog", str(catalog), "--json"],
    )

    assert result.exit_code == 0, result.stdout
    payload = json.loads(result.stdout)
    assert payload == {
        "count": 1,
        "models": [
            {
                "allowed_tenants": ["demo"],
                "latency_class": "low",
                "model_id": "local/fast",
                "provider": "local",
                "quality_floor": 0.5,
            }
        ],
    }
