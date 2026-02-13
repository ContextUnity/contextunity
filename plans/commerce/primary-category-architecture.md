# Primary/Secondary Category Architecture

## Status: Approved ✅

## Summary

Hybrid approach combining Oscar's standard ProductCategory M2M table with a JSONField for primary category tracking and URL history.

## Problem Statement

Products can belong to multiple categories, but need:
1. **One primary category** that defines the canonical URL path
2. **Secondary categories** for discovery/filtering (alternative paths)
3. **URL history** with 301 redirects when primary category changes
4. **Oscar compatibility** for admin, faceted search, sitemaps

## Decision: Hybrid Approach

### Why Not Pure JSON?

| Issue | Severity |
|-------|----------|
| Oscar expects ProductCategory table | 🔴 Breaking |
| Path denormalization (category rename → update all products) | 🔴 Critical |
| No FK constraints (orphan IDs) | 🟡 Medium |
| Admin UI complexity | 🟡 Medium |

### Why Hybrid?

```
ProductCategory table (Oscar standard) → FK integrity, Oscar compatible
+ 
JSONField (category_meta) → primary_id + URL history
```

## Data Model

### Product Model Extension

```python
class Product(AbstractProduct):
    """
    categories = ManyToManyField → ProductCategory (Oscar standard, inherited)
    category_meta = JSONField for primary flag + URL history
    """
    
    category_meta = models.JSONField(
        _("Category Metadata"),
        default=dict, 
        blank=True,
        help_text=_('{"primary_id": 123, "url_history": [...]}')
    )
```

### category_meta JSONField Structure

```json
{
    "primary_id": 1055,
    "url_history": [
        {
            "path": "/туризм/намети/tramp-scout-2/",
            "from_category_id": 1055,
            "moved_at": "2026-02-05T14:30:00Z"
        }
    ]
}
```

### Properties & Methods

```python
@property
def primary_category(self) -> Category | None:
    """Get primary category, fallback to first if not set."""
    primary_id = self.category_meta.get("primary_id")
    if primary_id:
        return self.categories.filter(id=primary_id).first()
    return self.categories.first()

@property
def secondary_categories(self):
    """All non-primary categories."""
    primary_id = self.category_meta.get("primary_id")
    if primary_id:
        return self.categories.exclude(id=primary_id)
    return self.categories.all()[1:]

def set_primary_category(self, category: Category, save_history=True):
    """Switch primary category, optionally saving old URL for redirect."""
    # Ensure category is in M2M
    if not self.categories.filter(id=category.id).exists():
        self.categories.add(category)
    
    # Save old URL to history
    if save_history:
        old_primary = self.primary_category
        if old_primary and old_primary.id != category.id:
            history = self.category_meta.setdefault("url_history", [])
            history.append({
                "path": self.get_absolute_url(),
                "from_category_id": old_primary.id,
                "moved_at": timezone.now().isoformat()
            })
    
    # Set new primary
    self.category_meta["primary_id"] = category.id
    self.save(update_fields=["category_meta"])

def add_secondary_category(self, category: Category):
    """Add category without changing primary."""
    self.categories.add(category)

def get_absolute_url(self) -> str:
    """URL based on primary category path."""
    primary = self.primary_category
    if primary:
        return f"{primary.get_absolute_url()}{self.slug}/"
    return f"/products/{self.slug}/"

def check_url_redirect(self, path: str) -> str | None:
    """Check if path needs redirect (is in URL history)."""
    for entry in self.category_meta.get("url_history", []):
        if entry.get("path") == path:
            return self.get_absolute_url()
    return None
```

## Middleware for Redirects

```python
# src/catalogue/middleware.py

class ProductURLRedirectMiddleware:
    """Handle 301 redirects for old product URLs."""
    
    def __init__(self, get_response):
        self.get_response = get_response
    
    def __call__(self, request):
        response = self.get_response(request)
        
        if response.status_code != 404:
            return response
        
        path = request.path
        
        # Check if any product has this in URL history
        from src.catalogue.models import Product
        
        product = Product.objects.filter(
            category_meta__url_history__contains=[{"path": path}]
        ).first()
        
        if product:
            new_url = product.get_absolute_url()
            return HttpResponsePermanentRedirect(new_url)
        
        return response
```

## Admin Integration

```python
# In Product admin, add action:

@admin.action(description="Set primary category")
def set_primary_category_action(modeladmin, request, queryset):
    # Show category selection modal
    pass

# Display in product list:
def primary_category_display(self, obj):
    primary = obj.primary_category
    return primary.name if primary else "-"
```

## Migration Notes

1. Add `category_meta` JSONField to Product
2. Data migration: set `primary_id` to first category for existing products
3. Add middleware to settings

## Query Examples

```python
# Products in category (including as secondary)
Product.objects.filter(categories=category)

# Products where category is PRIMARY
Product.objects.filter(category_meta__primary_id=category.id)

# Products with URL history containing specific path
Product.objects.filter(
    category_meta__url_history__contains=[{"path": "/old/path/"}]
)
```

## Benefits Summary

| Feature | Implementation |
|---------|---------------|
| Oscar compatible | ✅ Uses standard ProductCategory M2M |
| Fast primary switch | ✅ Single JSON update |
| FK constraints | ✅ Categories table |
| URL history | ✅ In category_meta JSON |
| Query by category | ✅ Standard M2M queries |
| Admin UI | ✅ Works with Oscar admin |
| Wagtail pages | ✅ Category.wiki_page OneToOne |
