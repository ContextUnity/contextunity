"""Wiki models package.

Hybrid Snippet + Page architecture:
- Snippets: lightweight models for Product FK/M2M
- Pages: optional wiki content for snippets

Product linking:
    Product.brand → FK(Brand snippet)
    Product.technologies → M2M(Technology snippet)

Wiki pages (optional, for rich content):
    BrandPage.brand → OneToOne(Brand snippet)
    TechnologyPage.technology → OneToOne(Technology snippet)
    TechnologyTypePage.tech_type → OneToOne(TechnologyType snippet)
    CategoryPage.category → OneToOne(Oscar Category)
"""

from .snippets import (
    Brand,
    Technology,
    TechnologyType,
)

from .pages import (
    ArticlePage,
    BrandCatalogPage,
    BrandIndexPage,
    BrandPage,
    CategoryIndexPage,
    CategoryPage,
    ServicePage,
    TechnologyTypePage,
    TechnologyIndexPage,
    TechnologyPage,
)

__all__ = [
    # Snippets
    "Brand",
    "Technology",
    "TechnologyType",
    # Pages
    "ArticlePage",
    "BrandCatalogPage",
    "BrandIndexPage",
    "BrandPage",
    "CategoryIndexPage",
    "CategoryPage",
    "ServicePage",
    "TechnologyTypePage",
    "TechnologyIndexPage",
    "TechnologyPage",
]
