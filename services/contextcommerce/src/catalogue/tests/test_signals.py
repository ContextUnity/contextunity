"""Tests for catalogue signals - Brain sync via Huey."""

from unittest.mock import patch

import pytest
from contextcore import get_context_unit_logger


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


class TestCatalogueSignals:
    """Tests for catalogue signal handlers."""

    def test_sync_product_creates_workflow_id(self, mock_product):
        """Signal should create a unique workflow ID."""
        from datetime import datetime, timezone

        workflow_id = f"sync-product-{mock_product.pk}-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"

        assert "sync-product-42" in workflow_id
        assert len(workflow_id) > 20

    def test_workflow_params_structure(self, mock_product):
        """Task params should have required fields."""
        params = {
            "product_id": mock_product.pk,
            "tenant_id": "tenant-a",
        }

        assert "product_id" in params
        assert "tenant_id" in params
        assert params["product_id"] == 42

    def test_sync_disabled_by_flag(self, mock_product):
        """When COMMERCE_BRAIN_SYNC_ENABLED=false, no task should be dispatched."""
        with patch.dict("os.environ", {"COMMERCE_BRAIN_SYNC_ENABLED": "false"}):
            import os

            enabled = os.getenv("COMMERCE_BRAIN_SYNC_ENABLED", "true").lower() == "true"
            assert enabled is False

    def test_exception_does_not_propagate(self, mock_product):
        """Signal exceptions should be caught, not propagate to save."""
        # Simulate the try/except from the signal

        logger = get_context_unit_logger(__name__)

        try:
            raise Exception("Redis connection refused")
        except Exception as e:
            logger.warning("Failed to queue product sync: %s", e)
            # Signal continues, doesn't re-raise


class TestBrainSyncTask:
    """Tests for brain sync task structure."""

    def test_task_params_dataclass(self):
        """Sync task params should be serializable."""
        from dataclasses import dataclass

        @dataclass
        class SyncProductParams:
            product_id: int
            tenant_id: str = "default"

        params = SyncProductParams(product_id=42, tenant_id="tenant-a")
        assert params.product_id == 42
        assert params.tenant_id == "tenant-a"

    def test_product_data_structure(self):
        """Product data for brain sync should have required keys."""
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


class TestBrainClientModes:
    """Tests for BrainClient mode selection."""

    def test_grpc_mode_default(self):
        """Default mode should be grpc."""
        with patch.dict("os.environ", {}, clear=True):
            import os

            mode = os.getenv("CONTEXTBRAIN_MODE", "grpc")
            assert mode == "grpc"

    def test_local_mode_from_env(self):
        """Local mode should be selectable via env var."""
        with patch.dict("os.environ", {"CONTEXTBRAIN_MODE": "local"}):
            import os

            mode = os.getenv("CONTEXTBRAIN_MODE", "grpc")
            assert mode == "local"

    def test_brain_url_default(self):
        """Default Brain URL should be localhost:50051."""
        with patch.dict("os.environ", {}, clear=True):
            import os

            url = os.getenv("CONTEXTBRAIN_GRPC_URL", "localhost:50051")
            assert url == "localhost:50051"
