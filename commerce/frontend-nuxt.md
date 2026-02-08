# Traverse Frontend — Nuxt 3 Commerce Application

> Створено: 2026-02-05
> Статус: 📋 Планування

## 🎯 Огляд

Headless e-commerce frontend на **Nuxt 3** для магазину outdoor-спорядження Traverse:

```
┌─────────────────────────────────────────────────────────────────┐
│                    Nuxt 3 Frontend                              │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────────────────┐  │
│  │   Catalog   │  │    Wiki     │  │   Checkout/Account      │  │
│  │  /products  │  │   /brands   │  │   /cart, /checkout      │  │
│  │ /categories │  │   /tech     │  │   /account              │  │
│  └─────────────┘  └─────────────┘  └─────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────────────┐
│             ContextCommerce GraphQL API                         │
│                  /api/graphql (Strawberry)                      │
│  ┌──────────────────┐  ┌──────────────────┐  ┌───────────────┐  │
│  │ Catalogue Types  │  │   Wiki Types     │  │  Cart/Order   │  │
│  │ Product, Category│  │ Brand, Technology│  │  Basket, Order│  │
│  └──────────────────┘  └──────────────────┘  └───────────────┘  │
└─────────────────────────────────────────────────────────────────┘
                              │
         ┌────────────────────┼────────────────────┐
         ▼                    ▼                    ▼
┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐
│  Django Oscar   │  │ Django Wagtail  │  │  ContextBrain   │
│  (Products)     │  │  (Wiki Pages)   │  │  (Search, KG)   │
└─────────────────┘  └─────────────────┘  └─────────────────┘
```

---

## 🌐 Multilingual Strategy (i18n)

### URL Structure

```
/en/products/blue-jacket          # English
/uk/products/synia-kurtka         # Ukrainian (transliterated slug)

/en/brands/arcteryx               # English
/uk/brands/arkteryks              # Ukrainian
```

### Implementation

| Layer | Approach |
|-------|----------|
| **Nuxt** | `@nuxtjs/i18n` module with `prefix_and_default` strategy |
| **GraphQL** | `lang` argument on all queries |
| **Django** | `TranslationMixin` with JSONField translations |

### GraphQL Query Example

```graphql
query Product($slug: String!, $lang: String = "en") {
  product(slug: $slug, lang: $lang) {
    name          # Returns translated name
    slug          # Returns translated slug
    description   # Returns translated description
    price {
      amount
      currency
    }
  }
}
```

### SEO: hreflang Tags

```html
<head>
  <link rel="alternate" hreflang="en" href="https://traverse.ua/en/products/blue-jacket" />
  <link rel="alternate" hreflang="uk" href="https://traverse.ua/uk/products/synia-kurtka" />
  <link rel="alternate" hreflang="x-default" href="https://traverse.ua/en/products/blue-jacket" />
</head>
```

---

## 📦 Tech Stack

| Component | Technology |
|-----------|------------|
| Framework | Nuxt 3 (Vue 3 + Vite) |
| State | Pinia |
| GraphQL | `@urql/vue` or `@apollo/client` |
| i18n | `@nuxtjs/i18n` |
| Styling | Tailwind CSS + DaisyUI |
| Icons | Heroicons / Lucide |
| Images | Nuxt Image (`@nuxt/image`) |
| SEO | `@nuxtjs/seo` |

---

## 🗂️ Project Structure

```
frontend/
├── nuxt.config.ts
├── app.vue
├── pages/
│   ├── index.vue                    # Homepage
│   ├── products/
│   │   ├── index.vue                # Product listing
│   │   └── [slug].vue               # Product detail
│   ├── categories/
│   │   └── [...path].vue            # Category tree
│   ├── brands/
│   │   ├── index.vue                # All brands
│   │   └── [slug].vue               # Brand page (wiki)
│   ├── technologies/
│   │   ├── index.vue                # All technologies
│   │   └── [slug].vue               # Technology page (wiki)
│   ├── cart.vue                     # Shopping cart
│   ├── checkout/
│   │   ├── index.vue                # Checkout flow
│   │   └── success.vue              # Order confirmation
│   └── account/
│       ├── index.vue                # Dashboard
│       ├── orders.vue               # Order history
│       └── profile.vue              # Profile settings
├── components/
│   ├── product/
│   │   ├── ProductCard.vue
│   │   ├── ProductGrid.vue
│   │   ├── ProductGallery.vue
│   │   └── ProductSpecs.vue
│   ├── catalog/
│   │   ├── CategoryNav.vue
│   │   ├── FilterSidebar.vue
│   │   └── SortDropdown.vue
│   ├── wiki/
│   │   ├── BrandHeader.vue
│   │   ├── TechnologyBadge.vue
│   │   └── RichContent.vue
│   ├── cart/
│   │   ├── CartDrawer.vue
│   │   ├── CartItem.vue
│   │   └── CartSummary.vue
│   └── common/
│       ├── Header.vue
│       ├── Footer.vue
│       ├── LanguageSwitcher.vue
│       └── SearchBar.vue
├── composables/
│   ├── useProduct.ts
│   ├── useCart.ts
│   ├── useAuth.ts
│   └── useSearch.ts
├── graphql/
│   ├── fragments/
│   │   ├── product.graphql
│   │   └── brand.graphql
│   ├── queries/
│   │   ├── products.graphql
│   │   ├── categories.graphql
│   │   └── brands.graphql
│   └── mutations/
│       ├── cart.graphql
│       └── checkout.graphql
├── i18n/
│   ├── en.json
│   └── uk.json
└── types/
    └── generated.ts                 # GraphQL codegen types
```

---

## 🔌 GraphQL API Requirements

### Queries (from graphql-frontend-api.md)

| Query | Description |
|-------|-------------|
| `products(filters, sort, lang)` | Product listing with pagination |
| `product(slug, lang)` | Single product by slug |
| `categories(lang)` | Category tree |
| `category(slug, lang)` | Single category with products |
| `brands(lang)` | All brands |
| `brand(slug, lang)` | Brand with products |
| `technologies(lang)` | All technologies |
| `technology(slug, lang)` | Technology with products |
| `search(query, lang)` | Full-text + semantic search |
| `basket` | Current user's basket |

### Mutations

| Mutation | Description |
|----------|-------------|
| `addToBasket(productId, quantity)` | Add item |
| `updateBasketLine(lineId, quantity)` | Update quantity |
| `removeFromBasket(lineId)` | Remove item |
| `checkout(input)` | Create order |

---

## 📋 Implementation Phases

### Phase 1: Foundation ⬜

- [ ] Init Nuxt 3 project
- [ ] Configure i18n with UK/EN
- [ ] Setup urql GraphQL client
- [ ] Create layout with Header/Footer
- [ ] Implement LanguageSwitcher

### Phase 2: Catalog ⬜

- [ ] Product listing page with filters
- [ ] Product detail page
- [ ] Category navigation
- [ ] Search functionality

### Phase 3: Wiki Integration ⬜

- [ ] Brand pages
- [ ] Technology pages
- [ ] Product-Brand-Technology linking

### Phase 4: Cart & Checkout ⬜

- [ ] Cart drawer/page
- [ ] Checkout flow
- [ ] Order confirmation

### Phase 5: Account ⬜

- [ ] Authentication (session-based or JWT)
- [ ] Order history
- [ ] Profile management

### Phase 6: Polish ⬜

- [ ] SEO optimization (meta, hreflang)
- [ ] Performance (ISR, caching)
- [ ] PWA support
- [ ] Analytics integration

---

## 🔗 Related Plans

- `plans/commerce/graphql-frontend-api.md` — GraphQL schema spec
- `plans/commerce/wiki-architecture.md` — Wagtail wiki integration
- `projects/traverse/PLAN.md` — Main project plan

---

## 📝 Notes

### Why Nuxt 3?

1. **SSR/SSG** — SEO-friendly server rendering
2. **Vue 3** — Composition API, better TypeScript
3. **File-based routing** — Automatic route generation
4. **Nitro** — Universal deployment (Vercel, Netlify, Node)
5. **@nuxt/image** — Automatic image optimization

### i18n URLs Best Practices

- Use prefix for all languages: `/en/...`, `/uk/...`
- Default language (EN) also has prefix for consistency
- Ukrainian slugs use transliteration (not translation)
- hreflang links on every page
