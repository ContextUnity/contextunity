# Horoshop API Sync + Canonical Product + Agent Workflows

## Overview

Цей план замінює поточний XML-пайплайн синхронізації з сайтом на пряму інтеграцію з Horoshop API, підтримує автоматичне наповнення контенту за допомогою агентів, та визначає канонічну модель товару, яка може редагуватися через Oscar/Wagtail.

## Goals

- Замінити `harvester site-sync import-xml` на **direct Horoshop API sync**
- Підтримувати **read + write** операції:
  - availability/status продукту
  - product content: description + SEO (якщо API дозволяє)
  - categories/pages/wiki якщо доступно
- Включити **automatic enrichment**: знайти продукти з залишком (supplier) але з пропущеним/слабким site контентом → згенерувати контент → зпушити в Horoshop
- Визначити **canonical product representation**, що може бути наповнено з:
  - supplier imports (Harvester)
  - site catalog (Horoshop)
  - manual edits в ContextCommerce (Oscar/Wagtail)

## Current State

### XML pipeline today

- Import: `harvester site-sync import-xml <file>`
- Normalize: `harvester site-sync normalize`
- Match: `harvester site-sync match`
- Export: `harvester site-sync export-feed`

### Current site sync schema

- `site_catalog.import_file`, `site_catalog.import_run`
- Staging: `site_catalog.category_raw`, `site_catalog.offer_raw`, `site_catalog.offer_image_raw`, `site_catalog.offer_param_raw`
- Normalized: `site_catalog.category`, `site_catalog.product`, `site_catalog.product_image`, `site_catalog.product_attribute`
- Matching: `site_catalog.product_match (site_product_id → harvester_product_id)`

## Horoshop API Integration Requirements

### Required Information

Вам потрібно надати одну з:
- **plain text / PDF export** документів Horoshop API
- **list of required endpoints** з прикладами curl
- **Postman collection / OpenAPI spec** якщо Horoshop надає

### Що потрібно підтвердити від Horoshop:

- **Base URL** на магазин
- **Auth method**:
  - API token type (bearer token / key+secret / basic auth)
  - required headers
  - token rotation/expiry
- **Permissions/scopes** що підтримує Horoshop (read-only vs read-write)
- **Rate limits** та paging model
- **Identifiers**:
  - product id / offer id
  - variant/SKU identifiers
  - category ids and hierarchy
- **Write surfaces**:
  - availability / stock quantity vs boolean availability
  - status fields (published/draft/hidden)
  - product description fields
  - SEO fields (title/description/h1/slug/canonical)
  - category assignment
  - pages/wiki endpoints (якщо є)

## Migration Strategy

### Phase 0 — Add Horoshop importer без schema changes

- Реалізувати новий importer (`SiteHoroshopImporter`) що:
  - створює новий `site_catalog.import_run`
  - заповнює `site_catalog.category_raw` і `site_catalog.offer_raw` з API даних
  - переиспользует існуючий logic normalization/matching без змін

### Phase 1 — Dual-run + parity

- Запускати XML import (якщо ще доступний) та Horoshop API import паралельно.
- Порівнювати:
  - counts: categories/offers
  - deltas: missing products
  - field parity: vendor_code/vendor, availability, price

### Phase 2 — Switch source of truth

- Зупинити XML import.
- Залишити `site_catalog.product_match` та matching flows.

### Phase 3 — Add write-back (Horoshop updates)

- Ввести контрольовані "mutation tools" що оновлюють Horoshop content/status.
- Всі оновлення логуються через Bisquit provenance.

## Agent Workflows (Automatic Content Completion)

### Workflow A — Find "in-stock but missing content"

Definition (draft):
- In stock: `dealer_stock_current.quantity > 0` OR іший сигнал availability
- Missing content:
  - site product має empty/short description
  - missing SEO title/description (якщо Horoshop експонує)

Pipeline:
1. **Inventory Scanner agent**
   - query Harvester DB for in-stock products (за dealer/brand filters)
2. **Site Completeness agent**
   - join з `site_catalog.product_match` та `site_catalog.product` (або `products.site_product` якщо використовується)
   - produce candidates needing enrichment
3. **Content Planner agent**
   - вирішує що генерувати:
    - description
    - SEO title/description
    - "wiki snippet" (якщо Wagtail page існує / заплановано)
4. **Research agent (Perplexity)**
   - gather public factual info (materials, technologies, key specs) під domain allowlist
5. **Copywriter agent (LLM)**
   - generate localized content (UA/EN), safety bounded
6. **Horoshop Update agent (API tool)**
   - patch тільки allowlisted Horoshop fields
7. **Audit/Trace agent**
   - persist:
     - envelope provenance
     - before/after hashes
     - confidence + sources

### Workflow B — Human-in-the-loop review

- Low-confidence items йдуть в ContextCommerce UI (Runs page):
  - показують diffs, sources, confidence
  - дозволяють approve/reject per field group

## Canonical Product Record (Proposal)

### What "canonical" means here

Canonical record це *best known merged view* продукту з explicit provenance, editable fields та stable identifiers.

### Proposed canonical field set

Identity:
- `product.id`
- `dealer_id`
- `sku` (стабільна ідентичність; не agent-editable)
- `extra_attrs.supplier_sku` (raw sku від постачальника)

Canonical naming:
- `product.name` = `product_type` (наприклад "Налобний ліхтар")
- `extra_attrs.display_name` = назва для користувачів в UI/сайті

Brand/model:
- `brand_id`, `brand.name`
- `model_id` → `products.model.name`

Attributes:
- `color_id` → `products.color.name`
- `variant`
- `extra_attrs.sex`
- `extra_attrs` (materials/composition/details)

Site linkage:
- `site_catalog.product.site_offer_id` (Horoshop id)
- site url
- site category id/path

## Open Questions

1. Чи є credentials та shop base URL для Horoshop API? Можете надати безпечним способом (env/config only)?
2. Які Horoshop fields є editable через API у вашому плані:
   - availability/status
   - description
   - SEO
   - categories
   - pages/wiki
3. Для stock: чи шлемо **boolean availability** тільки, чи реальну кількість (якщо Horoshop підтримує)?
4. Для canonical naming:
   - чи має `display_name` бути bilingual (UA/EN) зараз, чи пізніше?

## Definition of Done

- [ ] Horoshop API connector для read operations
- [ ] Phase 0 importer без схемних змін
- [ ] Dual-run parity validation спрацював
- [ ] Workflow A (agent-based automatic content completion)
- [ ] Workflow B (human-in-the-loop review)
- [ ] Write-back operations з auditing
- [ ] Canonical product model визначений та реалізований