# Product Class Implementation for ContextCommerce

## 1. System Overview
This plan describes the implementation of a structured product classification system in `contextcommerce` based on Django-Oscar's `ProductClass`. This system will allow for:
- Mapping diverse supplier categories into a unified store taxonomy.
- Defining specific attributes (Size, Color, Material) for different types of products.
- Automating the creation of Oscar products from harvester data.

## 2. Implementation Roadmap

### Phase 1: Classification & Taxonomy Mapping
1.  **Analyze Harvester Data**: Aggregate all `normalized_category` values from the `harvester_product` table to identify unique product types.
2.  **Define Store Classes**: Map identified product types to standard store classes (e.g., `Footwear`, `Apparel`, `Camping Equipment`).
3.  **Define Attribute Sets**: For each `ProductClass`, define a set of mandatory and optional `ProductAttribute` (e.g., `Apparel` gets `Size`, `Color`, `Gender`).

### Phase 2: Mapping Rule Engine
1.  **Create Mapping Table**: Implement a `TaxonomyMapping` model to store rules: `Normalized Category` -> `ProductClass`.
2.  **Attribute Resolver**: Develop logic to map raw supplier parameters (`params` field in `Product`) to specific `ProductClass` attributes.

### Phase 3: Canonical Worker & Automation
1.  **Implement Synchronization Task**: Create a background job (or Temporal workflow) to:
    - Iterate over `harvester_product` records with status `normalized`.
    - Retrieve or create an Oscar `Product` based on the linked `ProductClass`.
    - Create variants (SKU-specific children) for different sizes/colors.
    - Synchronize stock and prices.
2.  **Rich Media Sync**: Link harvester `images` and `description` to the Oscar product.

### Phase 4: SKU History & Change Detection
1.  **Port SKU Tracking**: Integrate the SKU normalization and history logic from the old harvester to detect format changes when product names match.
2.  **Update `extra_attrs`**: Ensure `sku_history` is maintained within the `Product` model.

## 3. Technical Implementation

### Models to Use
- `harvester.models.Product`: Source of data with normalized fields.
- `catalogue.models.ProductClass`: Oscar's classification entity.
- `catalogue.models.ProductAttribute`: Metadata definitions per class.
- `inventory.models.StockRecord`: Linking harvester products to site inventory.

### Sample Mapping Logic (Pseudo-code)
```python
def normalize_and_map(harv_product):
    category = harv_product.normalized_category
    product_class = TaxonomyMapping.objects.get(category=category).target_class
    
    # Extract attributes from params
    color = harv_product.params.get('color')
    size = harv_product.params.get('size')
        
    return product_class, color, size
```

## 4. Next Steps
- Verify Docker/PostgreSQL connection to allow schema migrations.
- Populate `harvester_product` with initial data from at least one supplier (e.g., Abris).
- Review and refine the `TaxonomyMapping` based on actual data.
