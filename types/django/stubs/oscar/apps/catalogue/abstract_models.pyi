"""Oscar catalogue abstract models (minimal surface for commerce extensions)."""

from typing import Self

from django.db import models
from django.db.models.fields.related_descriptors import ManyRelatedManager
from django.db.models.manager import Manager, RelatedManager
from django.db.models.query import QuerySet
from oscar.apps.catalogue.models import ProductImage

class AbstractCategory(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    name: str
    code: str | None
    slug: str
    description: str
    long_description: str
    meta_title: str | None
    meta_description: str | None
    image: models.ImageField
    is_public: bool
    ancestors_are_public: bool
    path: str
    depth: int
    numchild: int
    exclude_from_menu: bool

    @property
    def full_name(self) -> str: ...
    def move(self, target: AbstractCategory, pos: str | None = None) -> None: ...
    def get_parent(self) -> Self | None: ...
    def get_children(self) -> QuerySet[Self]: ...
    def get_absolute_url(self) -> str: ...
    def get_descendants_and_self(self) -> QuerySet[Self]: ...
    def is_root(self) -> bool: ...
    @classmethod
    def get_first_root_node(cls) -> Self: ...
    @classmethod
    def get_root_nodes(cls) -> QuerySet[Self]: ...

class AbstractProductClass(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    name: str
    slug: str
    requires_shipping: bool
    track_stock: bool

class AbstractProduct(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    STANDALONE: str
    PARENT: str
    CHILD: str

    title: str
    slug: str
    description: str
    meta_title: str | None
    meta_description: str | None
    product_class: models.ForeignKey
    upc: str | None
    is_public: bool
    structure: str
    parent: models.ForeignKey | None
    priority: int
    rating: float | None
    date_created: object
    date_updated: object
    is_discountable: bool
    categories: ManyRelatedManager[AbstractCategory, Self]
    stockrecords: RelatedManager[object]
    attribute_values: Manager[object]
    children: Manager[Self]

    def primary_image(self) -> ProductImage | None: ...
    def get_categories(self) -> QuerySet[AbstractCategory]: ...
    def is_standalone(self) -> bool: ...
    def is_parent(self) -> bool: ...
    def is_child(self) -> bool: ...

class AbstractProductAttribute(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    product_class: models.ForeignKey | None
    name: str
    code: str
    type: str
    required: bool
    option_group: models.ForeignKey | None

class AbstractProductAttributeValue(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    attribute: models.ForeignKey
    product: models.ForeignKey
    value_text: str | None
    value_integer: int | None
    value_boolean: bool | None
    value_float: float | None
    value_richtext: str | None
    value_date: object | None
    value_datetime: object | None
    value_option: models.ForeignKey | None
    value_file: models.FileField
    value_image: models.ImageField

class AbstractAttributeOptionGroup(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    name: str

class AbstractAttributeOption(models.Model):
    class Meta:
        abstract: bool
        app_label: str

    group: models.ForeignKey
    option: str
