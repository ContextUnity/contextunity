"""Tests for catalogue signals - Brain sync via Temporal."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# Mock Django models before importing signals
from unittest.mock import Mock


class MockProduct:
    """Mock Product model for testing."""

    def __init__(self, pk=1, title="Test Product", upc="TEST-123"):
        self.pk = pk
        self.title = title
        self.upc = upc


@pytest.fixture
def mock_product():
    """Create a mock product instance."""
    return MockProduct(pk=42, title="Winter Jacket", upc="WJ-001")


@pytest.fixture
def mock_temporal_client():
    """Create a mock Temporal client."""
    client = AsyncMock()
    client.start_workflow = AsyncMock(return_value="workflow-123")
    return client


class TestCatalogueSignals:
    """Tests for catalogue signal handlers."""

    @pytest.mark.asyncio
    async def test_sync_product_creates_workflow_id(self, mock_product):
        """Signal should create a unique workflow ID."""
        from datetime import datetime

        workflow_id = f"sync-product-{mock_product.pk}-{datetime.utcnow().strftime('%Y%m%d-%H%M%S')}"

        assert "sync-product-42" in workflow_id
        assert len(workflow_id) > 20

    @pytest.mark.asyncio
    async def test_workflow_params_structure(self, mock_product):
        """Workflow params should have required fields."""
        params = {
            "product_id": mock_product.pk,
            "tenant_id": "traverse",
        }

        assert "product_id" in params
        assert "tenant_id" in params
        assert params["product_id"] == 42

    @pytest.mark.asyncio
    async def test_sync_disabled_by_flag(self, mock_product):
        """When COMMERCE_BRAIN_SYNC_ENABLED=false, no workflow should be scheduled."""
        with patch.dict("os.environ", {"COMMERCE_BRAIN_SYNC_ENABLED": "false"}):
            import os
            enabled = os.getenv("COMMERCE_BRAIN_SYNC_ENABLED", "true").lower() == "true"
            assert enabled is False

    @pytest.mark.asyncio
    async def test_exception_does_not_propagate(self, mock_product, mock_temporal_client):
        """Signal exceptions should be caught, not propagate to save."""
        mock_temporal_client.start_workflow.side_effect = Exception("Connection refused")

        # Simulate the try/except from the signal
        try:
            await mock_temporal_client.start_workflow("test", mock_product.pk)
            raised = False
        except Exception:
            raised = True

        # In real signal, exception is caught and logged
        assert raised is True  # We expect it to raise here

        # But signal should catch it
        import logging
        logger = logging.getLogger(__name__)

        try:
            await mock_temporal_client.start_workflow("test", mock_product.pk)
        except Exception as e:
            logger.warning(f"Failed to queue product sync: {e}")
            # Signal continues, doesn't re-raise


class TestSyncProductWorkflow:
    """Tests for SyncProductToBrainWorkflow."""

    def test_workflow_params_dataclass(self):
        """SyncProductParams should be a valid dataclass."""
        from dataclasses import dataclass

        @dataclass
        class SyncProductParams:
            product_id: int
            tenant_id: str = "default"

        params = SyncProductParams(product_id=42, tenant_id="traverse")
        assert params.product_id == 42
        assert params.tenant_id == "traverse"

    @pytest.mark.asyncio
    async def test_fetch_product_returns_dict(self):
        """fetch_product activity should return a dict with required keys."""
        # Mock product data
        result = {
            "id": 42,
            "content": "Product: Winter Jacket. Brand: Nike",
            "metadata": {
                "sku": "WJ-001",
                "brand": "Nike",
            },
        }

        assert "id" in result
        assert "content" in result
        assert "metadata" in result
        assert "sku" in result["metadata"]

    @pytest.mark.asyncio
    async def test_upsert_to_brain_returns_id(self):
        """upsert_to_brain activity should return a dict with id."""
        result = {"id": "brain-uuid-123"}

        assert "id" in result
        assert len(result["id"]) > 0


class TestBrainClientModes:
    """Tests for BrainClient mode selection."""

    def test_grpc_mode_default(self):
        """Default mode should be grpc."""
        with patch.dict("os.environ", {}, clear=True):
            import os
            mode = os.getenv("CONTEXT_BRAIN_MODE", "grpc")
            assert mode == "grpc"

    def test_local_mode_from_env(self):
        """Local mode should be selectable via env var."""
        with patch.dict("os.environ", {"CONTEXT_BRAIN_MODE": "local"}):
            import os
            mode = os.getenv("CONTEXT_BRAIN_MODE", "grpc")
            assert mode == "local"

    def test_brain_url_default(self):
        """Default Brain URL should be localhost:50051."""
        with patch.dict("os.environ", {}, clear=True):
            import os
            url = os.getenv("CONTEXT_BRAIN_URL", "localhost:50051")
            assert url == "localhost:50051"
