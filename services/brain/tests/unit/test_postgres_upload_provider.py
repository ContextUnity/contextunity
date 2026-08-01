"""The retired external upload-provider contract is structurally absent."""

from importlib.util import find_spec
from pathlib import Path

import pytest
from pydantic import ValidationError

from contextunity.brain.ingestion.settings import IngestionConfig


def test_external_upload_provider_package_is_removed() -> None:
    assert find_spec("contextunity.brain.ingestion.upload_providers") is None


def test_external_vertex_upload_contract_is_removed() -> None:
    ingestion_root = Path(__file__).resolve().parents[2] / "src/contextunity/brain/ingestion"
    forbidden = (
        "rawBytes",
        "structData",
        "deploy_jsonl_files",
        "export_jsonl_per_type",
        "DiscoveryEngineV1Bindings",
        "GCloudUploadProvider",
        "PostgresUploadProvider",
    )
    violations = [
        f"{path.relative_to(ingestion_root)}:{name}"
        for path in ingestion_root.rglob("*.py")
        for name in forbidden
        if name in path.read_text(encoding="utf-8", errors="replace")
    ]
    assert not violations, f"Retired external upload contract reintroduced: {violations}"


@pytest.mark.parametrize(
    "upload",
    [
        {"provider": "postgres"},
        {"provider": "gcloud"},
        {"provider": "gcloud", "postgres": {}},
    ],
)
def test_retired_upload_config_is_rejected(upload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        IngestionConfig.model_validate({"upload": upload})
