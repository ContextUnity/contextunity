from pathlib import Path

import pytest
from contextunity.core.tokens import ContextToken, TokenBuilder
from contextunity.core.types import JsonDict

from contextunity.router.core.config import RouterConfig

from .auto_extract_test_support import _load_phase3_fixtures


@pytest.fixture
def access_token() -> ContextToken:
    return TokenBuilder().mint_root(
        user_ctx={},
        user_id="user-1",
        permissions=["brain:write"],
        ttl_s=3600,
        allowed_tenants=["acme_backend"],
    )


@pytest.fixture
def enabled_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> RouterConfig:
    config = RouterConfig()
    config.local_mode = True
    config.memory.dlq0_path = str(tmp_path / "router-dlq0.jsonl")
    config.memory.auto_extract.enabled = True
    config.memory.auto_extract.min_messages = 3

    config.memory.auto_extract.confidence_threshold = 0.6
    catalog_path = Path(__file__).resolve().parents[6] / "tests/fixtures/phase3/models.yml"
    monkeypatch.setenv("CU_ROUTER_CONDUCTOR_CATALOG_ROOTS", str(catalog_path.parent))
    config.conductor.models_catalog_path = str(catalog_path)
    config.memory.auto_extract.extraction_model = "mock/cheap-fast"
    return config


@pytest.fixture
def phase3_fixtures() -> JsonDict:
    return _load_phase3_fixtures()
