# GraphQL API для Frontend (Strawberry)

> Status: 📋 Deferred (until frontend implementation)
> Tech: `strawberry-graphql-django`

## Overview

Unified GraphQL API combining Oscar Products + Wagtail Wiki + Knowledge Graph with multilingual support (`lang` argument on all queries).

## Architecture

```
Frontend (Nuxt) → /graphql → Strawberry Schema
├── Catalogue: products, categories, variants, search
├── Wiki: brands, technologies, articles
├── Knowledge Graph: relations, similar products
├── Mutations: basket, checkout, auth
└── Redis cache + DataLoaders
```

## Key Decisions

- **Strawberry** over Graphene (native type hints, async, better DX)
- **lang argument** on all queries (EN/UK), uses TranslationMixin
- **DataLoaders** to avoid N+1
- **Redis caching** with TTL per query type

## Dependencies

```toml
strawberry-graphql = ">=0.220.0"
strawberry-graphql-django = ">=0.40.0"
django-redis = ">=5.4.0"
pyjwt = ">=2.8.0"
```

## Module Structure

```
src/graphql_api/
├── schema.py           # Root schema
├── types/              # Product, Category, Brand, Technology types
├── queries/            # Catalogue, Wiki, KG queries
├── mutations/          # Basket, Checkout, Auth
├── subscriptions/      # Stock updates
├── dataloaders.py      # Batch loaders
├── cache.py            # Redis caching
└── permissions.py      # Auth decorators
```

## Related
- `canonical-product-model.md` — Product type structure
- `frontend-nuxt.md` — Nuxt 3 frontend
- `wiki-architecture.md` — Wiki types
