"""Wiki Pages - Wagtail page models for brands, technologies, and content.

Architecture (Hybrid Snippet + Page):

    Snippets (lightweight, for Product linking):
        Brand, Technology, TechnologyCategory

    Pages (rich wiki content, optional):
        BrandPage.brand → OneToOne(Brand snippet)
        TechnologyPage.technology → OneToOne(Technology snippet)
        TechnologyCategoryPage.category → OneToOne(TechnologyCategory snippet)
        CategoryPage.category → OneToOne(Oscar Category)

    Products link to Snippets (not Pages):
        Product.brand → FK(Brand snippet)
        Product.technologies → M2M(Technology snippet)

Page hierarchy:
    WikiIndexPage
    ├── BrandIndexPage
    │   └── BrandPage (linked to Brand snippet)
    │       └── BrandCatalogPage (nestable)
    ├── TechnologyIndexPage
    │   └── TechnologyCategoryPage (linked to TechnologyCategory snippet)
    │       └── TechnologyPage (linked to Technology snippet, nestable)
    ├── CategoryIndexPage (NEW)
    │   └── CategoryPage (linked to Oscar Category)
    ├── ArticlePage
    └── ServicePage
"""

from __future__ import annotations

from django.db import models
from django.utils.translation import gettext_lazy as _
from modelcluster.fields import ParentalManyToManyField
from wagtail.admin.panels import FieldPanel, MultiFieldPanel
from wagtail.fields import RichTextField
from wagtail.models import Page
from wagtail.search import index


# =============================================================================
# Brand Pages
# =============================================================================


class BrandIndexPage(Page):
    """A-Z directory of all brands."""

    intro = RichTextField(_("Introduction"), blank=True)

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
    ]
    subpage_types = ["src_wiki.BrandPage"]
    max_count = 1

    class Meta:
        verbose_name = _("Brand Index")

    def get_context(self, request):
        ctx = super().get_context(request)
        # Get all Brand snippets, optionally with pages
        from .snippets import Brand

        brands = Brand.objects.all().order_by("name")
        ctx["brands_by_letter"] = self._group_by_letter(brands)
        ctx["total"] = brands.count()
        return ctx

    @staticmethod
    def _group_by_letter(brands):
        result = {}
        for brand in brands:
            letter = brand.name[0].upper()
            result.setdefault(letter, []).append(brand)
        return result


class BrandPage(Page):
    """Wiki page for a Brand snippet.

    Optional - Brand snippets can exist without pages.
    Products link to Brand snippet, not to this page.
    """

    # Link to Brand snippet (optional initially, required after migration)
    brand = models.OneToOneField(
        "src_wiki.Brand",
        on_delete=models.PROTECT,
        related_name="page",
        verbose_name=_("Brand"),
        null=True,
        blank=True,
    )

    # Content fields
    logo = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Logo"),
    )
    country = models.CharField(
        _("Country of Origin"),
        max_length=2,
        blank=True,
        help_text=_("ISO 3166-1 alpha-2 code (e.g., UA, US, DE)"),
    )
    website = models.URLField(_("Official Website"), blank=True)
    founded_year = models.PositiveSmallIntegerField(
        _("Year Founded"), null=True, blank=True
    )

    tagline = models.CharField(_("Tagline"), max_length=255, blank=True)
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Hero Image"),
    )
    history = RichTextField(_("History"), blank=True)
    sizing_guide = RichTextField(_("Sizing Guide"), blank=True)

    # Technologies used by this brand's products
    uses_technologies = ParentalManyToManyField(
        "src_wiki.Technology",
        blank=True,
        related_name="used_by_brand_pages",
        verbose_name=_("Technologies Used"),
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("brand"),
                FieldPanel("logo"),
            ],
            heading=_("Brand Identity"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("country"),
                FieldPanel("website"),
                FieldPanel("founded_year"),
            ],
            heading=_("Brand Info"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("tagline"),
                FieldPanel("hero_image"),
            ],
            heading=_("Hero Section"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("history"),
            ],
            heading=_("About"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("sizing_guide"),
            ],
            heading=_("Sizing Guide"),
            classname="collapsed",
        ),
        MultiFieldPanel(
            [
                FieldPanel("uses_technologies"),
            ],
            heading=_("Technologies"),
        ),
    ]
    search_fields = Page.search_fields + [
        index.SearchField("tagline"),
        index.SearchField("history"),
    ]

    parent_page_types = ["src_wiki.BrandIndexPage"]
    subpage_types = ["src_wiki.BrandCatalogPage"]

    class Meta:
        verbose_name = _("Brand Page")

    def get_context(self, request):
        ctx = super().get_context(request)
        # Products linked to the Brand snippet
        ctx["products"] = self.brand.products.filter(is_public=True)[:20]
        # Technologies owned by this brand
        ctx["owned_technologies"] = self.brand.owned_technologies.all()
        ctx["catalogs"] = self.get_children().live().specific()
        return ctx


class BrandCatalogPage(Page):
    """Catalog page within brand - nestable to any depth."""

    brand = models.ForeignKey(
        "src_wiki.Brand", on_delete=models.PROTECT, related_name="catalog_pages"
    )
    description = RichTextField(_("Description"), blank=True)
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    SORT_CHOICES = [
        ("manual", _("Manual")),
        ("price_asc", _("Price ↑")),
        ("price_desc", _("Price ↓")),
        ("newest", _("Newest")),
        ("name", _("Name")),
    ]
    sort_order = models.CharField(
        _("Sort"), max_length=20, choices=SORT_CHOICES, default="manual"
    )
    featured_technologies = ParentalManyToManyField(
        "src_wiki.Technology", blank=True, related_name="featured_in_catalogs"
    )

    content_panels = Page.content_panels + [
        FieldPanel("brand"),
        FieldPanel("description"),
        FieldPanel("hero_image"),
        FieldPanel("sort_order"),
        FieldPanel("featured_technologies"),
    ]
    search_fields = Page.search_fields + [index.SearchField("description")]

    parent_page_types = ["src_wiki.BrandPage", "src_wiki.BrandCatalogPage"]
    subpage_types = ["src_wiki.BrandCatalogPage"]

    class Meta:
        verbose_name = _("Brand Catalog Page")

    def get_context(self, request):
        ctx = super().get_context(request)
        ctx["children"] = self.get_children().live().specific()
        return ctx


# =============================================================================
# Technology Pages
# =============================================================================


class TechnologyIndexPage(Page):
    """Index of all technologies by category."""

    intro = RichTextField(_("Introduction"), blank=True)

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
    ]
    subpage_types = ["src_wiki.TechnologyTypePage", "src_wiki.TechnologyPage"]
    max_count = 1

    class Meta:
        verbose_name = _("Technology Index")

    def get_context(self, request):
        ctx = super().get_context(request)
        from .snippets import TechnologyType

        ctx["types"] = TechnologyType.objects.all()
        children = self.get_children().live().specific()
        ctx["type_pages"] = [c for c in children if isinstance(c, TechnologyTypePage)]
        ctx["technology_pages"] = [c for c in children if isinstance(c, TechnologyPage)]
        return ctx


class TechnologyTypePage(Page):
    """Wiki page for a TechnologyType snippet.

    Optional - TechnologyType snippets can exist without pages.
    """

    # Link to TechnologyType snippet
    tech_type = models.OneToOneField(
        "src_wiki.TechnologyType",
        on_delete=models.PROTECT,
        related_name="page",
        verbose_name=_("Type"),
        null=True,
        blank=True,
    )

    # Content fields
    icon = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Icon"),
    )
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Hero Image"),
    )
    description = RichTextField(_("Description"), blank=True)

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("tech_type"),
                FieldPanel("icon"),
            ],
            heading=_("Type Identity"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("hero_image"),
                FieldPanel("description"),
            ],
            heading=_("Content"),
        ),
    ]

    search_fields = Page.search_fields + [
        index.SearchField("description"),
    ]

    parent_page_types = ["src_wiki.TechnologyIndexPage", "src_wiki.TechnologyTypePage"]
    subpage_types = ["src_wiki.TechnologyTypePage", "src_wiki.TechnologyPage"]

    class Meta:
        verbose_name = _("Technology Type Page")

    def get_context(self, request):
        ctx = super().get_context(request)
        ctx["technologies"] = self.tech_type.technologies.filter(parent=None)
        ctx["subtypes"] = self.get_children().live().specific()
        return ctx


class TechnologyPage(Page):
    """Wiki page for a Technology snippet.

    Optional - Technology snippets can exist without pages.
    Products link to Technology snippet (M2M), not to this page.
    """

    # Link to Technology snippet
    technology = models.OneToOneField(
        "src_wiki.Technology",
        on_delete=models.PROTECT,
        related_name="page",
        verbose_name=_("Technology"),
        null=True,
        blank=True,
    )

    # Content fields
    tagline = models.CharField(_("Tagline"), max_length=255, blank=True)
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Hero Image"),
    )
    description = RichTextField(
        _("Description"), blank=True, help_text=_("Technology description and features")
    )
    how_it_works = RichTextField(_("How It Works"), blank=True)

    # Technical specs
    specs = models.JSONField(
        _("Technical Specifications"),
        default=dict,
        blank=True,
        help_text=_('{"waterproof_mm": 28000, "breathability_g": 25000}'),
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("technology"),
            ],
            heading=_("Technology Identity"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("tagline"),
                FieldPanel("hero_image"),
            ],
            heading=_("Hero Section"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("description"),
                FieldPanel("how_it_works"),
            ],
            heading=_("Content"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("specs"),
            ],
            heading=_("Technical Specs"),
            classname="collapsed",
        ),
    ]

    search_fields = Page.search_fields + [
        index.SearchField("tagline"),
        index.SearchField("description"),
        index.SearchField("how_it_works"),
    ]

    parent_page_types = [
        "src_wiki.TechnologyIndexPage",
        "src_wiki.TechnologyTypePage",
        "src_wiki.TechnologyPage",
    ]
    subpage_types = ["src_wiki.TechnologyPage"]

    class Meta:
        verbose_name = _("Technology Page")

    def get_context(self, request):
        ctx = super().get_context(request)
        tech = self.technology

        # Products using this technology (via snippet)
        ctx["products"] = tech.products.filter(is_public=True)[:20]
        ctx["owner_brand"] = tech.owner_brand
        ctx["specs"] = self.specs
        ctx["parent_tech"] = tech.parent
        ctx["related"] = tech.variants.all() if tech.variants.exists() else []

        # Variant pages (child TechnologyPages)
        ctx["variants"] = self.get_children().live().specific()
        if ctx["variants"]:
            ctx["comparison"] = self._comparison_table(ctx["variants"])

        return ctx

    @staticmethod
    def _comparison_table(variants) -> dict | None:
        """Build specs comparison table from variant pages."""
        variants = list(variants)
        if not variants:
            return None

        keys = set()
        for v in variants:
            if hasattr(v, "specs") and v.specs:
                keys.update(v.specs.keys())

        if not keys:
            return None

        return {
            "headers": ["Spec"] + [v.title for v in variants],
            "rows": [
                [k.replace("_", " ").title()]
                + [getattr(v, "specs", {}).get(k, "—") for v in variants]
                for k in sorted(keys)
            ],
        }


# =============================================================================
# Category Pages (for Oscar Category)
# =============================================================================


class CategoryIndexPage(Page):
    """Index of product categories."""

    intro = RichTextField(_("Introduction"), blank=True)

    content_panels = Page.content_panels + [
        FieldPanel("intro"),
    ]
    subpage_types = ["src_wiki.CategoryPage"]
    max_count = 1

    class Meta:
        verbose_name = _("Category Index")

    def get_context(self, request):
        ctx = super().get_context(request)
        from src.catalogue.models import Category

        ctx["categories"] = Category.get_root_nodes()
        return ctx


class CategoryPage(Page):
    """Wiki page for an Oscar Category.

    Optional - Categories can exist without wiki pages.
    Products use Oscar's standard category assignment.
    """

    # Link to Oscar Category
    category = models.OneToOneField(
        "catalogue.Category",
        on_delete=models.PROTECT,
        related_name="wiki_page",
        verbose_name=_("Category"),
        null=True,
        blank=True,
    )

    # Content fields
    hero_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("Hero Image"),
    )
    description = RichTextField(_("Description"), blank=True)
    buying_guide = RichTextField(_("Buying Guide"), blank=True)

    # Featured content
    featured_brands = ParentalManyToManyField(
        "src_wiki.Brand",
        blank=True,
        related_name="featured_in_categories",
        verbose_name=_("Featured Brands"),
    )
    featured_technologies = ParentalManyToManyField(
        "src_wiki.Technology",
        blank=True,
        related_name="featured_in_category_pages",
        verbose_name=_("Featured Technologies"),
    )

    content_panels = Page.content_panels + [
        MultiFieldPanel(
            [
                FieldPanel("category"),
            ],
            heading=_("Category"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("hero_image"),
                FieldPanel("description"),
            ],
            heading=_("Content"),
        ),
        MultiFieldPanel(
            [
                FieldPanel("buying_guide"),
            ],
            heading=_("Buying Guide"),
            classname="collapsed",
        ),
        MultiFieldPanel(
            [
                FieldPanel("featured_brands"),
                FieldPanel("featured_technologies"),
            ],
            heading=_("Featured"),
        ),
    ]

    search_fields = Page.search_fields + [
        index.SearchField("description"),
        index.SearchField("buying_guide"),
    ]

    parent_page_types = ["src_wiki.CategoryIndexPage", "src_wiki.CategoryPage"]
    subpage_types = ["src_wiki.CategoryPage"]

    class Meta:
        verbose_name = _("Category Page")

    def get_context(self, request):
        ctx = super().get_context(request)
        ctx["products"] = self.category.get_products()[:20]
        ctx["subcategories"] = self.category.get_children()
        return ctx


# =============================================================================
# Content Pages
# =============================================================================


class ServicePage(Page):
    """Service pages: Delivery, Payment, Returns, FAQ."""

    body = RichTextField(_("Content"))
    icon = models.CharField(_("Icon"), max_length=50, blank=True)

    content_panels = Page.content_panels + [
        FieldPanel("icon"),
        FieldPanel("body"),
    ]
    search_fields = Page.search_fields + [index.SearchField("body")]

    class Meta:
        verbose_name = _("Service Page")


class ArticlePage(Page):
    """Blog/article pages."""

    excerpt = models.TextField(_("Excerpt"), blank=True, max_length=500)
    body = RichTextField(_("Content"))
    featured_image = models.ForeignKey(
        "wagtailimages.Image",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    publish_date = models.DateField(_("Publish Date"), null=True, blank=True)

    # Link to snippets (not pages)
    related_brands = ParentalManyToManyField(
        "src_wiki.Brand", blank=True, related_name="articles"
    )
    related_technologies = ParentalManyToManyField(
        "src_wiki.Technology", blank=True, related_name="articles"
    )

    content_panels = Page.content_panels + [
        FieldPanel("excerpt"),
        FieldPanel("featured_image"),
        FieldPanel("publish_date"),
        FieldPanel("body"),
        MultiFieldPanel(
            [
                FieldPanel("related_brands"),
                FieldPanel("related_technologies"),
            ],
            heading=_("Related"),
        ),
    ]
    search_fields = Page.search_fields + [
        index.SearchField("excerpt"),
        index.SearchField("body"),
    ]

    class Meta:
        verbose_name = _("Article")
        ordering = ["-publish_date"]
