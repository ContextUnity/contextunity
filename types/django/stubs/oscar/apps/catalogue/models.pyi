"""Oscar catalogue concrete models (minimal surface)."""

from django.db import models
from oscar.apps.catalogue.abstract_models import (
    AbstractAttributeOption,
    AbstractAttributeOptionGroup,
    AbstractCategory,
    AbstractProduct,
    AbstractProductAttribute,
    AbstractProductAttributeValue,
    AbstractProductClass,
)

class Category(AbstractCategory): ...
class Product(AbstractProduct): ...
class ProductClass(AbstractProductClass): ...
class ProductAttribute(AbstractProductAttribute): ...
class ProductAttributeValue(AbstractProductAttributeValue): ...
class AttributeOptionGroup(AbstractAttributeOptionGroup): ...
class AttributeOption(AbstractAttributeOption): ...

class ProductImage(models.Model):
    id: int
    product_id: int
    product: models.ForeignKey
    original: models.ImageField
    caption: str
    display_order: int
