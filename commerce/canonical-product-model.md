# Canonical Product Model & Classification

## Overview

This plan defines the "Canonical Product" — the central, merged, and enriched representation of a product in ContextCommerce/Oscar. It also covers the mechanism for mapping diverse supplier data into this canonical structure using Oscar's `ProductClass` system.

## 1. Canonical Record Definition

The Canonical Record is the *best known merged view* of a product with explicit provenance, editable fields, and stable identifiers. It serves as the source of truth for the storefront (Traverse) and external sync (Horoshop).

### Field Schema

#### Identity
*   **`product.id`** (Internal PK)
*   **`product.upc`** (Canonical SKU) — Stable identifier, not agent-editable.
*   **`product.extra_attrs.supplier_sku`** — Raw SKU from supplier.
*   **`product.extra_attrs.dealer_id`** — Source dealer (for unmerged products).

#### Naming & SEO
*   **`product.title`** — Official full name (e.g., "Arcteryx Beta AR Jacket Men's Black L").
*   **`product.extra_attrs.short_name`** — Marketing name (e.g., "Куртка Beta AR").
*   **`product.extra_attrs.product_type`** — Functional type (e.g., "Налобний ліхтар").
*   **`product.description`** — Rich HTML description (generated/edited).

#### Classification
*   **`product.product_class`** — Oscar Class (e.g., "Footwear", "Apparel").
*   **`product.category`** — Primary catalog category.

#### Attributes (Rich)
*   **`brand`** — Linked to `harvester_brand`.
*   **`model`** — Linked to extracted model entity.
*   **`color`** — Normalized color (linked to Taxonomy).
*   **`size`** — Normalized size (linked to Taxonomy).
*   **`gender`** — Normalized gender.
*   **`tech_specs`** — JSON-structured specs (Material, Weight, Membrane, etc.).

#### Site Linkage
*   **`site_catalog.product.site_offer_id`** — ID in Horoshop.
*   **`site_url`** — Public URL.

---

## 2. Product Class System (Oscar)

We use Django-Oscar's `ProductClass` to enforce schemas for different types of products.

### Classes & Attributes
| Product Class | Mandatory Attributes | Optional Attributes |
| :--- | :--- | :--- |
| **Apparel** | Size, Color, Gender, Material | Fit, Layering |
| **Footwear** | Size (EU/US), Color, Gender | Outsole, Waterproof |
| **Backpacks** | Volume (L), Weight (g) | Frame Type, Raincover |
| **Tents** | Capacity (persons), Weight | Seasons, Material |

### Mapping Logic (Harvester -> Canonical)

1.  **Analyze**: Harvester aggregates `normalized_category` from imports.
2.  **Map**: `TaxonomyMapping` table rules link `normalized_category` → `ProductClass`.
    *   Example: `outdoor.apparel.jackets` → `Apparel`
3.  **Resolve Attributes**:
    *   Parser extracts `params` from raw supplier data.
    *   Mapper converts params to `ProductAttribute` values (e.g., "Вага: 450г" -> `weight_g=450`).

---

## 3. Implementation Roadmap

### Phase 1: Classification Infrastructure
- [ ] Define initial `ProductClass` list in Oscar (via fixture/migration).
- [ ] Create `ProductAttribute` definitions for each class.
- [ ] Implement `TaxonomyMapping` model (Rule Engine).

### Phase 2: Canonical Worker
- [ ] Create `CanonicalSyncAgent` (Worker/Router):
    - Reads `harvester_dealer_product` (status: `enriched`).
    - Resolves `ProductClass`.
    - Creates/Updates Oscar `Product`.
    - Creates Variants (Child Products) for Size/Color combinations.
    - Syncs Media (Images).

### Phase 3: SKU History & Change Detection
- [ ] Port SKU tracking logic to detect format changes.
- [ ] Ensure persistence of `sku_history`.

---

## 4. Provenance & Editing
*   All changes to Canonical fields must be logged.
*   **Agents** initiate patches (proposals).
*   **Humans** approve patches via Admin Copilot.
*   **Locking**: Fields can be locked to prevent Agent overwrite (e.g., manually written description).
