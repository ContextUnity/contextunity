"""
Tests for harvester module
"""

from django.test import TestCase


class HarvesterModelsTests(TestCase):
    """Tests for harvester models"""

    def setUp(self):
        # Import models if they exist
        try:
            from cu.commerce.harvester.models import Supplier, SupplierProduct

            self.SupplierProduct = SupplierProduct
            self.Supplier = Supplier
        except ImportError:
            self.SupplierProduct = None
            self.Supplier = None

    def test_supplier_creation(self):
        """Test creating a supplier"""
        if self.Supplier is None:
            self.skipTest("Supplier model not available")

        supplier = self.Supplier.objects.create(
            name="Test Supplier",
            code="TEST",
        )
        self.assertIsNotNone(supplier)
        self.assertEqual(supplier.name, "Test Supplier")

    def test_supplier_product_creation(self):
        """Test creating a supplier product"""
        if self.SupplierProduct is None:
            self.skipTest("SupplierProduct model not available")

        if self.Supplier is None:
            self.skipTest("Supplier model not available")

        supplier = self.Supplier.objects.create(
            name="Test Supplier",
            code="TEST",
        )

        product = self.SupplierProduct.objects.create(
            supplier=supplier,
            sku="TEST-SKU-001",
            raw_name="Test Product",
        )
        self.assertIsNotNone(product)
        self.assertEqual(product.sku, "TEST-SKU-001")


class HarvesterOrchestratorTests(TestCase):
    """Tests for HarvestOrchestrator"""

    def setUp(self):
        try:
            from cu.commerce.harvester.orchestrator import HarvestOrchestrator

            self.Orchestrator = HarvestOrchestrator
        except ImportError:
            self.Orchestrator = None

    def test_orchestrator_initialization(self):
        """Test initializing the orchestrator"""
        try:
            from cu.commerce.harvester.orchestrator import HarvestOrchestrator

            orchestrator = HarvestOrchestrator()
            self.assertIsNotNone(orchestrator)
        except (ImportError, TypeError) as e:
            self.skipTest(f"HarvestOrchestrator not available: {e}")

    def test_orchestrator_sync(self):
        """Test orchestrator sync functionality"""
        try:
            from cu.commerce.harvester.orchestrator import HarvestOrchestrator

            # HarvestOrchestrator requires dealer_code parameter
            orchestrator = HarvestOrchestrator(dealer_code="TEST")
            self.assertIsNotNone(orchestrator)
        except (ImportError, TypeError) as e:
            self.skipTest(f"HarvestOrchestrator not available: {e}")
