from django.db import models
from oscar.apps.catalogue.abstract_models import AbstractProduct, AbstractCategory
from django.utils.translation import gettext_lazy as _


class Brand(models.Model):
    name = models.CharField(_("Name"), max_length=255, unique=True, db_index=True)
    slug = models.SlugField(_("Slug"), max_length=255, unique=True)
    description_summary = models.TextField(
        _("Description Summary"), blank=True
    )  # Lexicon Output
    brain_node_id = models.CharField(max_length=64, blank=True)  # Graph Ref

    class Meta:
        db_table = "catalogue_brand"
        verbose_name = _("Brand")
        verbose_name_plural = _("Brands")

    def __str__(self):
        return self.name


class Category(AbstractCategory):
    # Oscar's AbstractCategory uses treebeard MP_Node (path, depth, numchild)
    # which is fundamentally similar to LTREE for hierarchy.
    # We add custom PIM fields here if needed.
    is_ready_for_site = models.BooleanField(default=False)

    class Meta(AbstractCategory.Meta):
        db_table = "catalogue_category"


class Product(AbstractProduct):
    brand = models.ForeignKey(
        Brand,
        on_delete=models.PROTECT,
        related_name="products",
        verbose_name=_("Brand"),
        null=True,
        blank=True,
    )
    canonical_model_name = models.CharField(
        _("Canonical Model Name"), max_length=255, db_index=True, blank=True
    )
    canonical_variant = models.CharField(
        _("Canonical Variant"), max_length=255, blank=True
    )
    manufacturer_sku = models.CharField(
        _("Manufacturer SKU (MPN)"), max_length=128, db_index=True, blank=True
    )
    harvester_id = models.BigIntegerField(
        _("Harvester SSoT ID"), db_index=True, null=True, blank=True
    )

    gender = models.CharField(
        _("Gender"),
        max_length=20,
        choices=[
            ("men", _("Men")),
            ("women", _("Women")),
            ("unisex", _("Unisex")),
            ("kids", _("Kids")),
        ],
        blank=True,
    )

    # Content & History
    site_urls = models.JSONField(_("Site URL History"), default=list, blank=True)
    extra_attrs = models.JSONField(_("Extra Attributes"), default=dict, blank=True)

    # Brain Integration
    brain_embedding_id = models.CharField(max_length=64, blank=True)

    class Meta(AbstractProduct.Meta):
        db_table = "catalogue_product"

    def __str__(self):
        return f"{self.brand.name if self.brand else ''} {self.title}"


# Required for Oscar fork
from oscar.apps.catalogue.models import *  # noqa: F403, E402
