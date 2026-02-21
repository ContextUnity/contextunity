---
title: "Product Class & Taxonomy Mapping"
description: "How ContextCommerce standardizes disparate supplier hierarchies into a unified Oscar E-commerce schema."
---

When harvesting data via `contextcommerce`, the system often encounters supplier catalogs offering vastly different conceptual categorizations for identical product archetypes. For instance, Supplier A considers a tent as `Camping > Tents`, while Supplier B considers it as `Outdoor Gear > Shelters`. Submits to the e-commerce store directly would create heavily fragmented taxonomy strings in Django Oscar.

To address this, ContextCommerce employs a `TaxonomyMapping` implementation mapped straight to Oscar's `ProductClass`.

## 1. Core Logic

ContextCommerce creates an automatic translation layer between "Normalized Supplier Category" strings and exact Oscar Database schemas.

1. **Harvester Ingests Data:** Data lands into `harvester_product` containing raw supplier groupings. Gardener normalizes these categories utilizing its NLP Batch logic.
2. **TaxonomyMapping Model**: The `harvester.models.TaxonomyMapping` maps the cleaned, generic identifier down to an explicit `oscar.core.ProductClass`.
3. **Product Attributes Generation**: Each `ProductClass` maps directly to its required `ProductAttribute` configuration. For instance, a generalized "Tent" maps to `ProductClass(Camping Tent)` which explicitly demands an `attribute(Capacity)` or an `attribute(Season)`.

### Automatic Normalization Example
When the Canonical Worker synchronizes the system, the mapping logic behaves conceptually like this:

```python
def normalize_and_map(harv_product):
    category = harv_product.normalized_category
    
    # Resolves internal store class based on unified rule system
    product_class = TaxonomyMapping.objects.get(category=category).target_class
    
    # Automatically extract nested JSON fields mapping strictly to Oscar Attributes
    color = harv_product.params.get('color')
    size = harv_product.params.get('size')
    
    return product_class, color, size
```

## 2. History & Change Detection

Once products are correctly classified into their optimal `ProductClass`, changes in the upstream supplier database don't necessarily destroy existing items on the storefront.

ContextCommerce implements **SKU Tracking** utilizing an `extra_attrs` schema. If a `harvester_product` matching an identical downstream product alters its parent hierarchy drastically, the mapping logic flags it against its `sku_history`. The system detects formula changes seamlessly while preserving the hard mappings verified securely via Human-In-The-Loop tools embedded dynamically into the administrator module interface.
