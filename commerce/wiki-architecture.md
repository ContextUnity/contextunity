# Wiki Architecture (Brands, Technologies, Content)

> Status: ✅ Done
> App: `contextcommerce/src/wiki/` (label: `src_wiki`)

## Data Summary

| Entity | Count | Details |
|--------|-------|---------|
| Brand | 180 | 76 linked to Horoshop external_id |
| Technology | 33 | 6 categories |
| TechnologyCategory | 6 | Membranes, Insulation, Soles, etc. |
| DealerProduct.wiki_brand | 1087 | Products linked to brands |

## Architecture

```
WIKI (Wagtail Snippets + Pages)
├── Brand (snippet) ──→ BrandPage ──→ BrandCatalogPage (nestable)
├── TechnologyCategory (snippet) ──→ TechCategoryPage
├── Technology (snippet) ──→ TechnologyPage
└── ArticlePage, ServicePage

CATALOGUE (Oscar)
├── Product.brand = FK(wiki.Brand)
├── Product.technologies = M2M(wiki.Technology)
└── Product.catalog_pages = M2M(wiki.BrandCatalogPage)
```

## Key Design Decisions

- **Brand** lives in `wiki/`, NOT `catalogue/` — wiki entity with rich content
- **Technology** has family hierarchy (Gore-Tex → Gore-Tex Pro) via self-referential FK
- **BrandCatalogPage** is nestable — supports infinite depth for brand collections
- Products linked to technology variants appear in family page
- `wagtail-ai` AIPanel for one-click content generation

## i18n

- `TranslationMixin` + `translations` JSONField on all models
- English canonical, Ukrainian in `translations.uk`
- Auto-slug via `transliterate` library
- No django-parler, no wagtail-localize

## Files

| File | Purpose |
|------|---------|
| `src/wiki/models/snippets.py` | Brand, Technology, TechnologyCategory |
| `src/wiki/models/pages.py` | BrandPage, TechnologyPage, etc. |
| `src/core/translations.py` | TranslationMixin |
| `src/core/translations_admin.py` | TranslatableModelAdmin |

## Mise Tasks

```bash
mise run sync-brands        # Horoshop → wiki.Brand
mise run setup-wiki         # Create index pages
mise run seed-technologies  # Seed technologies
```

## Related
- `i18n-implementation.md` — TranslationPanel, toggle behavior
- `ai-agents-pipeline.md` — Lexicon agent for wiki content
