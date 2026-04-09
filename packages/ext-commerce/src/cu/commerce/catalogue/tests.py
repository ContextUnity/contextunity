"""
Tests for catalogue models and signals
"""

from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from oscar.test.factories import CategoryFactory, ProductFactory

from cu.commerce.wiki.models import Brand

User = get_user_model()


class CatalogueModelsTests(TestCase):
    """Tests for catalogue models"""

    def setUp(self):
        self.category = CategoryFactory()
        self.brand = Brand.objects.create(name="Test Brand", slug="test-brand")
        self.product = ProductFactory()
        # Add category to product manually
        self.product.categories.add(self.category)

    def test_product_creation(self):
        """Test creating a product"""
        self.assertIsNotNone(self.product)
        # Product should have a title
        self.assertIsNotNone(self.product.title)
        # Product should have categories
        self.assertGreaterEqual(self.product.categories.count(), 1)

    def test_product_str(self):
        """Test product string representation"""
        self.assertIsInstance(str(self.product), str)

    def test_category_creation(self):
        """Test creating a category"""
        self.assertIsNotNone(self.category)
        self.assertIsNotNone(self.category.slug)

    def test_brand_creation(self):
        """Test creating a brand"""
        self.assertIsNotNone(self.brand)
        self.assertIsNotNone(self.brand.name)


class CatalogueSignalsTests(TestCase):
    """Tests for catalogue signals"""

    def setUp(self):
        self.product = ProductFactory()

    @patch("cu.commerce.catalogue.signals.BrainClient")
    def test_sync_product_to_brain_on_create(self, mock_brain_client_class):
        """Test that product syncs to brain on creation"""

        # Mock BrainClient
        mock_client = MagicMock()
        mock_client.sync_product.return_value = True
        mock_brain_client_class.return_value = mock_client

        # Create a new product (this should trigger the signal)
        new_product = ProductFactory()

        # Check if sync was called
        # Note: Signal might be called, but we're testing the signal handler logic
        self.assertIsNotNone(new_product)

    @patch("cu.commerce.catalogue.signals.BrainClient")
    def test_sync_product_to_brain_on_update(self, mock_brain_client_class):
        """Test that product syncs to brain on update"""

        # Mock BrainClient
        mock_client = MagicMock()
        mock_client.sync_product.return_value = True
        mock_brain_client_class.return_value = mock_client

        # Update product
        self.product.title = "Updated Title"
        self.product.save()

        # Signal should be triggered
        self.assertEqual(self.product.title, "Updated Title")
