# ContextCommerce Admin Copilot Interface

> Оновлено: 2026-02-06 — Додано Django Unfold + HTMX OOB Swaps

## Overview

Цей план описує інтерактивний інтерфейс у Django Admin з чатом+інструментами, який:
- Використовує **Django Unfold** для сучасного UI
- Реалізує **HTMX Out-Of-Band (OOB) swaps** для динамічного оновлення полів
- Викликає **Gardener AI Agent** для збагачення товарів
- Підтримує allowlisted патчі та аудитованість змін

## Technology Stack

### Admin Framework: Django Unfold

```bash
uv add django-unfold
```

**Чому Unfold:**
- Сучасний Tailwind-based UI
- Collapsible sections, tabs, badges
- Native dark mode
- Easy customization via templates

**settings.py:**
```python
INSTALLED_APPS = [
    "unfold",  # BEFORE django.contrib.admin
    "unfold.contrib.filters",
    "unfold.contrib.forms",
    "django.contrib.admin",
    # ...
]
```

### HTMX + OOB Swaps

**Ключова ідея:** AI Enrich button викликає endpoint, який повертає:
1. Success/error message в target container
2. **OOB swaps** для оновлення полів форми без reload

```html
<!-- Button triggers AI enrichment -->
<button hx-post="/api/ai/enrich-product/123/"
        hx-target="#ai-enrich-container"
        hx-swap="innerHTML">
    🤖 AI Enrich
</button>

<!-- Response includes OOB swaps -->
<div class="alert alert-success">✅ Enriched!</div>

<input id="id_title" name="title" value="New AI Title" hx-swap-oob="true" />
<textarea id="id_description" hx-swap-oob="true">New AI Description</textarea>
```

---

## Implementation

### 1. Product Admin with Unfold + HTMX

**`src/catalogue/admin.py`:**

```python
from django.contrib import admin
from django.utils.html import format_html
from unfold.admin import ModelAdmin
from unfold.decorators import action

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


@admin.register(Product)
class ProductAdmin(ModelAdmin):
    """Oscar Product Admin with Unfold UI and AI Enrich via HTMX."""
    
    list_display = ['title', 'upc', 'product_class', 'is_public', 'ai_status_badge']
    list_filter = ['product_class', 'is_public', 'date_updated']
    search_fields = ['title', 'upc', 'description']
    
    # Unfold specific
    warn_unsaved_form = True
    compressed_fields = True
    
    fieldsets = (
        (None, {
            'fields': ('upc', 'title', 'slug', 'description'),
        }),
        ('AI Enrichment', {
            'fields': ('ai_enrich_button',),
            'classes': ('tab',),
            'description': 'Use AI to enhance product content',
        }),
        ('Classification', {
            'fields': ('product_class', 'categories', 'parent'),
        }),
        ('Visibility', {
            'fields': ('is_public', 'is_discountable'),
        }),
    )
    
    readonly_fields = ['ai_enrich_button']
    
    def ai_status_badge(self, obj):
        """Show AI enrichment status in list view."""
        if obj.metadata.get('ai_enriched'):
            return format_html('<span class="badge badge-success">AI ✓</span>')
        return format_html('<span class="badge badge-secondary">—</span>')
    ai_status_badge.short_description = 'AI'
    
    def ai_enrich_button(self, obj):
        """HTMX-powered AI Enrich button with OOB swaps."""
        if not obj.pk:
            return "Save product first to enable AI enrichment"
        
        return format_html('''
            <div id="ai-enrich-container">
                <button type="button"
                    class="btn btn-primary"
                    hx-post="/api/ai/enrich-product/{pk}/"
                    hx-target="#ai-enrich-container"
                    hx-swap="innerHTML"
                    hx-indicator="#ai-spinner"
                    hx-confirm="Run AI enrichment? This will update title, description and attributes.">
                    <span id="ai-spinner" class="htmx-indicator">
                        <svg class="animate-spin h-4 w-4 mr-2" viewBox="0 0 24 24">
                            <circle class="opacity-25" cx="12" cy="12" r="10" 
                                    stroke="currentColor" stroke-width="4"></circle>
                            <path class="opacity-75" fill="currentColor" 
                                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z"></path>
                        </svg>
                    </span>
                    🤖 AI Enrich
                </button>
                <p class="text-sm text-gray-500 mt-2">Powered by Gardener AI Agent</p>
            </div>
        ''', pk=obj.pk)
    ai_enrich_button.short_description = 'AI Enrichment'
    
    class Media:
        js = ['https://unpkg.com/htmx.org@1.9.10']
```

### 2. AI Enrich Endpoint (HTMX OOB Response)

**`src/api/views/ai_enrich.py`:**

```python
from django.http import HttpResponse
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
from django.utils import timezone

from oscar.core.loading import get_model

Product = get_model('catalogue', 'Product')


@method_decorator(csrf_exempt, name='dispatch')
class AIEnrichProductView(View):
    """HTMX endpoint for AI product enrichment with OOB swaps."""
    
    async def post(self, request, pk):
        try:
            product = await Product.objects.aget(pk=pk)
        except Product.DoesNotExist:
            return HttpResponse("Product not found", status=404)
        
        # Call Gardener AI Agent
        from src.api.services.gardener import GardenerService
        gardener = GardenerService()
        
        result = await gardener.enrich_product(product)
        
        if result.success:
            # Update product metadata
            product.metadata['ai_enriched'] = True
            product.metadata['ai_enriched_at'] = timezone.now().isoformat()
            await product.asave()
            
            # Return success + OOB swaps for form fields
            return HttpResponse(f'''
                <div class="alert alert-success mb-4">
                    ✅ Product enriched successfully!
                    <button type="button" class="btn btn-sm btn-outline-primary ml-2"
                        onclick="location.reload()">
                        Refresh to see changes
                    </button>
                </div>
                
                <!-- OOB Swap: Update title field -->
                <input type="text" 
                       name="title" 
                       value="{result.title}"
                       id="id_title"
                       hx-swap-oob="true"
                       class="form-control" />
                
                <!-- OOB Swap: Update description field -->
                <textarea name="description"
                          id="id_description"
                          hx-swap-oob="true"
                          class="form-control">{result.description}</textarea>
            ''')
        else:
            return HttpResponse(f'''
                <div class="alert alert-danger">
                    ❌ Enrichment failed: {result.error}
                </div>
                <button type="button" class="btn btn-primary mt-2"
                    hx-post="/api/ai/enrich-product/{pk}/"
                    hx-target="#ai-enrich-container"
                    hx-swap="innerHTML">
                    🔄 Retry
                </button>
            ''')
```

---

## UI/UX: Chat + Mutable Diff Form (Phase 2)

### Layout

```
┌─────────────────────────────────────────────────────────────────────┐
│  Product: Arc'teryx Beta AR Jacket                          [Save] │
├─────────────────────────────────────────────────────────────────────┤
│                                                                     │
│  ┌─────────────────────┐  ┌─────────────────────────────────────┐  │
│  │  Chat + AI Tools    │  │  Form Fields                        │  │
│  │  ─────────────────  │  │  ─────────────────────────────────  │  │
│  │                     │  │                                     │  │
│  │  [User] Покращи     │  │  Title: [Arc'teryx Beta AR Jacket]  │  │
│  │  опис товару        │  │                     ▲ AI suggested  │  │
│  │                     │  │                                     │  │
│  │  [AI] Пропоную:     │  │  Description:                       │  │
│  │  "Легендарна..."    │  │  ┌─────────────────────────────────┐│  │
│  │                     │  │  │ Легендарна куртка для...        ││  │
│  │  [Apply] [Reject]   │  │  │                    ▲ AI draft   ││  │
│  │                     │  │  └─────────────────────────────────┘│  │
│  │  ─────────────────  │  │                                     │  │
│  │  🤖 AI Enrich       │  │  [Attributes Tab] [Images Tab]      │  │
│  │  📋 Suggest Patch   │  │                                     │  │
│  │  ✅ Verify Data     │  │                                     │  │
│  └─────────────────────┘  └─────────────────────────────────────┘  │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘
```

### SSE Streaming (for long operations)

```python
# views/sse.py
from django.http import StreamingHttpResponse

async def ai_stream_view(request, run_id):
    """SSE endpoint for streaming AI operation progress."""
    
    async def event_stream():
        async for event in get_run_events(run_id):
            yield f"event: {event.type}\n"
            yield f"data: {event.data}\n\n"
    
    return StreamingHttpResponse(
        event_stream(),
        content_type='text/event-stream'
    )
```

---

## Security: Granular Permission Model

### Allowlisted Patch Types

| Permission | Fields | Auto-apply Threshold |
|------------|--------|---------------------|
| `CATALOG_PATCH_TITLE` | title, short_name | confidence > 0.9 |
| `CATALOG_PATCH_DESCRIPTION` | description | confidence > 0.85 |
| `CATALOG_PATCH_CATEGORY` | category_id | confidence > 0.8 |
| `CATALOG_PATCH_ATTRIBUTES` | color, size, gender | confidence > 0.9 |

### Audit Trail

```python
class PatchAuditLog(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    
    patch_type = models.CharField(max_length=50)
    field_name = models.CharField(max_length=100)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    
    confidence = models.FloatField(null=True)
    sources = models.JSONField(default=list)  # provenance
    
    applied_at = models.DateTimeField(auto_now_add=True)
    applied_by = models.CharField(max_length=20)  # 'user', 'auto', 'ai'
```

---

## Definition of Done

### Phase 1: AI Enrich Button ✅ DONE (2026-02-06)
- [x] Django Unfold installed and configured → `config/settings.py`
- [x] ProductAdmin with AI Enrich button → `src/catalogue/admin.py`
- [x] HTMX OOB swaps for field updates → `src/api/views/ai_enrich.py`
- [x] API endpoint at `/api/ai/enrich-product/<pk>/` → `src/api/urls.py`
- [x] GardenerService placeholder → `src/api/views/ai_enrich.py`
- [ ] Full Gardener AI integration (pending Router connection)

### Phase 2: Chat Interface 📋 PLANNED
- [ ] Left panel with chat history
- [ ] SSE streaming for long operations
- [ ] Patch proposal UI (diff view)
- [ ] Apply/Reject buttons

### Phase 3: Audit & Permissions 📋 PLANNED
- [ ] PatchAuditLog model
- [ ] Granular permission checks
- [ ] Auto-apply based on confidence
- [ ] Provenance tracking

---

## Full Implementation Plan

See `docs/headless-pim-plan.md` for comprehensive architecture documentation.