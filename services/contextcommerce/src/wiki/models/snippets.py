"""Wiki Snippets - Lightweight models for Product linking.

These are minimal metadata models for Product ForeignKey/M2M relationships.
Optional wiki Pages can extend these with full content (via OneToOne).

Architecture:
    Product.brand → FK(Brand snippet)
    Product.technologies → M2M(Technology snippet)

    BrandPage.brand → OneToOne(Brand snippet) [optional wiki page]
    TechnologyPage.technology → OneToOne(Technology snippet) [optional]

This allows:
    1. Fast import of brands/technologies from external channels (snippets only)
    2. Gradual content creation via wiki pages (by Gardener AI)
    3. Products always have valid brand/tech references
"""

from django.db import models
from django.utils.translation import gettext_lazy as _
from wagtail.admin.panels import FieldPanel
from wagtail.snippets.models import register_snippet


@register_snippet
class Brand(models.Model):
    """Brand snippet - minimal model for Product.brand FK.

    Wiki content is in optional BrandPage (OneToOne).
    """

    name = models.CharField(_("Name"), max_length=255)
    slug = models.SlugField(_("Slug"), max_length=255, unique=True)
    external_id = models.CharField(
        _("External ID"),
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
        help_text=_("ID from external source system"),
    )

    # Optional logo for listing views
    logo = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Logo"),
    )

    panels = [
        FieldPanel("name"),
        FieldPanel("slug"),
        FieldPanel("external_id"),
        FieldPanel("logo"),
    ]

    class Meta:
        verbose_name = _("Brand")
        verbose_name_plural = _("Brands")
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def wiki_page(self):
        """Get associated BrandPage if exists."""
        return getattr(self, "page", None)


@register_snippet
class TechnologyType(models.Model):
    """Technology type snippet - groups technologies.

    E.g., Membranes, Insulation, Soles, Fabrics.
    Wiki content is in optional TechnologyTypePage.
    """

    name = models.CharField(_("Name"), max_length=255)
    slug = models.SlugField(_("Slug"), max_length=255, unique=True)
    external_id = models.CharField(
        _("External ID"),
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )
    description = models.TextField(_("Description"), blank=True)

    panels = [
        FieldPanel("name"),
        FieldPanel("slug"),
        FieldPanel("external_id"),
        FieldPanel("description"),
    ]

    class Meta:
        verbose_name = _("Тип технології")
        verbose_name_plural = _("Типи технологій")
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def wiki_page(self):
        """Get associated TechnologyTypePage if exists."""
        return getattr(self, "page", None)


@register_snippet
class Technology(models.Model):
    """Technology snippet - minimal model for Product.technologies M2M.

    E.g., Gore-Tex, Vibram, PrimaLoft.
    Wiki content is in optional TechnologyPage.
    """

    name = models.CharField(_("Name"), max_length=255)
    slug = models.SlugField(_("Slug"), max_length=255, unique=True)
    external_id = models.CharField(
        _("External ID"),
        max_length=64,
        unique=True,
        null=True,
        blank=True,
        db_index=True,
    )

    type = models.ForeignKey(
        TechnologyType,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="technologies",
        verbose_name=_("Type"),
    )
    owner_brand = models.ForeignKey(
        Brand,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="owned_technologies",
        verbose_name=_("Owner Brand"),
        help_text=_("Brand that owns this technology (e.g., Gore for Gore-Tex)"),
    )

    # For technology families (Gore-Tex → Gore-Tex Pro, Gore-Tex Active)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="variants",
        verbose_name=_("Parent Technology"),
    )

    panels = [
        FieldPanel("name"),
        FieldPanel("slug"),
        FieldPanel("external_id"),
        FieldPanel("type"),
        FieldPanel("owner_brand"),
        FieldPanel("parent"),
    ]

    class Meta:
        verbose_name = _("Technology")
        verbose_name_plural = _("Technologies")
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def wiki_page(self):
        """Get associated TechnologyPage if exists."""
        return getattr(self, "page", None)
