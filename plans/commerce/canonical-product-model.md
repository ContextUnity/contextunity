# Canonical Product Model & Classification

## Overview

This plan defines the "Canonical Product" — the central, merged, and enriched representation of a product in ContextCommerce/Oscar. It also covers the mechanism for mapping diverse supplier data into this canonical structure using Oscar's `ProductClass` system.

## 1. Canonical Record Definition

The Canonical Record is the *best known merged view* of a product with explicit provenance, editable fields, and stable identifiers. It serves as the source of truth for the storefront and external sync.

### Core Oscar Fields (Product Model)

| Field | Type | Description |
|-------|------|-------------|
| `id` | PK | Internal database ID |
| `upc` | CharField | Canonical SKU (unique, stable identifier) |
| `title` | CharField | Primary product name (canonical language) |
| `description` | TextField | Rich description (canonical language) |
| `slug` | SlugField | URL-safe identifier |
| `structure` | Enum | STANDALONE, PARENT, CHILD |
| `parent` | FK | Parent product (for CHILD variants) |
| `product_class` | FK | Oscar ProductClass (Apparel, Footwear, etc.) |
| `brand` | FK | Link to wiki.Brand |
| `manufacturer_sku` | CharField | MPN (Manufacturer Part Number) |
| `is_public` | Boolean | Visibility on storefront |

### Translations JSONField

Multilingual content using TranslationMixin:

```python
translations = {
    "title": {"uk": "Куртка Sierra", "en": "Sierra Jacket"},
    "mod_title": {"uk": "Чорний / M", "en": "Black / M"},  # Variant display name
    "description": {"uk": "Опис...", "en": "Description..."},
}
```

**API:**
- `product.get_title('uk')` → Ukrainian title or fallback
- `product.get_translated('mod_title', 'uk')` → Variant name

### Extra Attributes JSONField

Structured storage for additional product data:

```python
extra_attrs = {
    # === Warranty ===
    "warranty_term": 12,                    # Months
    "warranty_type": {"uk": "Виробник", "en": "Manufacturer"},
    
    # === SEO (multilingual) ===
    "meta_title": {"uk": "...", "en": "..."},
    "meta_description": {"uk": "...", "en": "..."},
    "meta_keywords": {"uk": "...", "en": "..."},
    
    # === Pricing ===
    "price_old": 2814,                      # Old price (for promotions)
    
    # === Images (phased migration structure) ===
    "images": [                             # Variant-specific
        {
            "horoshop_url": "https://...",  # Source URL
            "cdn_url": None,                # CDN URL (after migration)
            "status": "pending"             # pending | synced | failed
        }
    ],
    "gallery_common": [                     # Shared images (PARENT)
        {"horoshop_url": "...", "cdn_url": None, "status": "pending"}
    ],
    
    # === Source-specific metadata ===
    "supplier_sku": "ABC-123",              # Raw SKU from supplier
    "dealer_id": 42,                        # Source dealer FK
    "source_link": "https://...",           # Original product URL
    "source_presence_id": 1,                # Stock status ID
    "source_presence": {"uk": "В наявності", "en": "In stock"},
    "source_color": {"uk": "Чорний", "en": "Black"},
    "source_icons": ["Новинка", "Хіт"],     # Promotional badges
    "source_creation_time": "2023-11-24",
}
```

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
| **Sleeping Gear** | Temperature Rating, Weight | Fill Type, Shape |

### Variant Strategy (PARENT/CHILD)

Products with variants (size, color) use Oscar's structure:

1. **PARENT** product: Holds shared data (title, description, gallery_common)
2. **CHILD** products: Hold variant-specific data (size, color, price, images)

**Grouping Logic:**
- Products with the same title = variants of one model
- First product becomes PARENT, others become CHILD

---

## 3. Implementation Status

### ✅ Complete

- [x] ProductClass fixtures (39 classes with translations)
- [x] ProductAttribute fixtures (192 attributes)
- [x] TranslationMixin for multilingual fields
- [x] extra_attrs structure for warranty, SEO, images
- [x] Title-based variant grouping (PARENT/CHILD)
- [x] Brand integration (wiki.Brand FK)

### ⏳ Pending

- [ ] TaxonomyMapping model (Rule Engine)
- [ ] CanonicalSyncAgent (DealerProduct → Oscar Product)
- [ ] Background image upload to CDN
- [ ] ProductImage creation from extra_attrs

---

## 4. Provenance & Editing

*   All changes to Canonical fields must be logged.
*   **Agents** initiate patches (proposals).
*   **Humans** approve patches via Admin Copilot.
*   **Locking**: Fields can be locked to prevent Agent overwrite (e.g., manually written description).

