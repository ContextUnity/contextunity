from pathlib import Path
from unittest.mock import AsyncMock

from contextunity.core.tokens import ContextToken

from contextunity.router.modules.models.base import BaseLLM
from contextunity.router.modules.models.types import ProviderInfo

_REPO_ROOT = Path(__file__).resolve().parents[5]
CATALOG_PATH = _REPO_ROOT / "tests" / "fixtures" / "phase3" / "models.yml"


def _make_state(**kwargs):
    """Fixture to generate generic state for testing node executors."""
    state = {
        "tenant_id": "test_tenant",
        "messages": [],
        "__token__": ContextToken(
            token_id="test-executor",
            user_id="test-user",
            allowed_tenants=("test_tenant",),
            permissions=("tool:*",),
        ),
        "metadata": {
            "project_id": "test_project",
            "project_config": {"project_id": "test_project"},
        },
    }
    state.update(kwargs)
    return state


def _make_llm_mock() -> AsyncMock:
    """Return an LLM double that satisfies the synchronous gateway contract."""
    model = AsyncMock(spec=BaseLLM)
    model.model_key = "test/mock-llm"
    model.provider_info = ProviderInfo(
        provider="test",
        model_name="mock-llm",
        model_key=model.model_key,
    )
    model.is_retryable.return_value = False
    model.compute_retry_delay.return_value = 0.0
    return model
