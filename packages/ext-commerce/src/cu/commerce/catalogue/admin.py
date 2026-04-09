"""Django Admin for Oscar catalogue models with Jazzmin UI and AI enrichment.

Features:
- Jazzmin modern admin UI with collapsible fieldsets
- Translation toggles (🇬🇧/📝) for translatable fields
- AI Enrich button with HTMX OOB swaps
- Rich text editing for description fields via CKEditor
- Variant management (parent/child products)
- Product attributes inline editing
- SEO meta fields
"""

from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django_ckeditor_5.widgets import CKEditor5Widget
from oscar.core.loading import get_model

from cu.commerce.catalogue.models import PatchAuditLog
from cu.commerce.core.translations_admin import TranslatableModelAdmin

Category = get_model("catalogue", "Category")
Product = get_model("catalogue", "Product")
ProductClass = get_model("catalogue", "ProductClass")
ProductAttribute = get_model("catalogue", "ProductAttribute")
ProductAttributeValue = get_model("catalogue", "ProductAttributeValue")
AttributeOptionGroup = get_model("catalogue", "AttributeOptionGroup")
AttributeOption = get_model("catalogue", "AttributeOption")


# Unregister default Oscar admins if they exist
for model in [
    Category,
    Product,
    ProductClass,
    ProductAttribute,
    ProductAttributeValue,
    AttributeOptionGroup,
    AttributeOption,
]:
    try:
        admin.site.unregister(model)
    except admin.sites.NotRegistered:
        pass


# =============================================================================
# Jazzmin + Translation Mixin
# =============================================================================


class JazzminTranslatableAdmin(TranslatableModelAdmin, admin.ModelAdmin):
    """Combined ModelAdmin with Jazzmin UI and translation support.

    Inherits:
    - TranslatableAdminMixin for inline translation toggles (first for MRO)
    - admin.ModelAdmin (Django) for Jazzmin styling
    """

    pass


# =============================================================================
# Category Admin
# =============================================================================


class CategoryForm(forms.ModelForm):
    """Form with CKEditor for description."""

    description = forms.CharField(widget=CKEditor5Widget(), required=False)
    meta_description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    class Meta:
        model = Category
        fields = "__all__"


@admin.register(Category)
class CategoryAdmin(JazzminTranslatableAdmin):
    """Category admin with Unfold UI and translation toggle for name/description/slug."""

    form = CategoryForm
    list_display = ["name", "slug", "is_ready_for_site", "depth"]
    list_filter = ["is_ready_for_site", "depth"]
    search_fields = ["name"]
    prepopulated_fields = {"slug": ("name",)}

    translatable_fields = ["name", "description", "slug"]
    exclude = ["translations"]

    fieldsets = (
        (
            None,
            {
                "fields": ("name", "slug", "description", "is_ready_for_site"),
            },
        ),
        (
            "SEO",
            {
                "fields": ("meta_title", "meta_description"),
                "classes": ("collapse",),
            },
        ),
        (
            "External",
            {
                "fields": ("external_id",),
                "classes": ("collapse",),
            },
        ),
    )


# =============================================================================
# ProductClass Admin
# =============================================================================


class ProductAttributeInline(admin.TabularInline):
    """Inline for product class attributes."""

    model = ProductAttribute
    extra = 1
    fields = ["name", "code", "type", "required", "option_group"]
    autocomplete_fields = ["option_group"]


@admin.register(ProductClass)
class ProductClassAdmin(JazzminTranslatableAdmin):
    """ProductClass admin with Unfold UI and translation toggle."""

    list_display = ["name", "requires_shipping", "track_stock", "attribute_count"]
    search_fields = ["name"]
    inlines = [ProductAttributeInline]

    translatable_fields = ["name"]
    exclude = ["translations"]

    @admin.display(description="Attributes")
    def attribute_count(self, obj):
        return obj.attributes.count()


# =============================================================================
# ProductAttribute Admin
# =============================================================================


@admin.register(ProductAttribute)
class ProductAttributeAdmin(JazzminTranslatableAdmin):
    """ProductAttribute admin with Unfold UI and translation toggle."""

    list_display = ["name", "code", "product_class", "type"]
    list_filter = ["product_class", "type"]
    search_fields = ["name", "code"]

    translatable_fields = ["name"]
    exclude = ["translations"]


# =============================================================================
# ProductAttributeValue Admin
# =============================================================================


@admin.register(ProductAttributeValue)
class ProductAttributeValueAdmin(admin.ModelAdmin):
    """Standalone list view for all product attribute values."""

    list_display = ["product", "attribute", "value_text_short", "product_class_display"]
    list_filter = ["attribute__product_class", "attribute"]
    search_fields = ["product__title", "product__upc", "attribute__name", "value_text"]
    raw_id_fields = ["product", "attribute"]
    list_select_related = ["product", "attribute", "attribute__product_class"]
    list_per_page = 50

    @admin.display(description="Value")
    def value_text_short(self, obj):
        v = obj.value_text or str(obj.value or "")
        return v[:80] + "…" if len(v) > 80 else v

    @admin.display(description="Product Type")
    def product_class_display(self, obj):
        pc = obj.attribute.product_class if obj.attribute else None
        return pc.name if pc else "—"


# =============================================================================
# AttributeOptionGroup Admin
# =============================================================================


class AttributeOptionInline(admin.TabularInline):
    """Inline for attribute options."""

    model = AttributeOption
    extra = 3


@admin.register(AttributeOptionGroup)
class AttributeOptionGroupAdmin(JazzminTranslatableAdmin):
    """AttributeOptionGroup admin with Unfold UI and translation toggle."""

    list_display = ["name", "option_count"]
    search_fields = ["name"]
    inlines = [AttributeOptionInline]

    translatable_fields = ["name"]
    exclude = ["translations"]

    @admin.display(description="Options")
    def option_count(self, obj):
        return obj.options.count()


# =============================================================================
# AttributeOption Admin
# =============================================================================


@admin.register(AttributeOption)
class AttributeOptionAdmin(JazzminTranslatableAdmin):
    """AttributeOption admin with Unfold UI and translation toggle."""

    list_display = ["option", "group"]
    list_filter = ["group"]
    search_fields = ["option"]
    autocomplete_fields = ["group"]

    translatable_fields = ["option"]
    exclude = ["translations"]


# =============================================================================
# Product Admin with Tabs, Variants, Attributes, SEO
# =============================================================================


class ProductForm(forms.ModelForm):
    """Form with CKEditor for description and SEO fields."""

    description = forms.CharField(widget=CKEditor5Widget(), required=False, label="Description")

    # SEO fields - will be stored in extra_attrs JSON
    meta_title = forms.CharField(
        max_length=70,
        required=False,
        label="Meta Title",
        help_text="SEO title (max 70 characters)",
    )
    meta_description = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=160,
        required=False,
        label="Meta Description",
        help_text="SEO description (max 160 characters)",
    )
    meta_keywords = forms.CharField(
        max_length=255,
        required=False,
        label="Meta Keywords",
        help_text="Comma-separated keywords",
    )

    class Meta:
        model = Product
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Load SEO from extra_attrs
            extra = self.instance.extra_attrs or {}
            seo = extra.get("seo", {})
            self.fields["meta_title"].initial = seo.get("title", "")
            self.fields["meta_description"].initial = seo.get("description", "")
            self.fields["meta_keywords"].initial = seo.get("keywords", "")

    def save(self, commit=True):
        instance = super().save(commit=False)

        # Save SEO to extra_attrs
        if not instance.extra_attrs:
            instance.extra_attrs = {}

        instance.extra_attrs["seo"] = {
            "title": self.cleaned_data.get("meta_title", ""),
            "description": self.cleaned_data.get("meta_description", ""),
            "keywords": self.cleaned_data.get("meta_keywords", ""),
        }

        if commit:
            instance.save()
            self.save_m2m()

        return instance


class ProductAttributeValueInline(admin.TabularInline):
    """Inline for product attribute values."""

    model = ProductAttributeValue
    extra = 0
    fields = [
        "attribute",
        "value_text",
        "value_integer",
        "value_float",
        "value_boolean",
        "value_option",
    ]
    raw_id_fields = ["attribute"]

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.select_related("attribute", "value_option")


class ChildProductInline(admin.TabularInline):
    """Inline for child products (variants)."""

    model = Product
    fk_name = "parent"
    extra = 0
    fields = ["title", "upc", "canonical_variant", "is_public"]
    readonly_fields = ["title"]
    show_change_link = True
    verbose_name = "Variant"
    verbose_name_plural = "Variants"

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(structure=Product.CHILD)


class ProductImageInline(admin.TabularInline):
    """Inline for product images."""

    model = get_model("catalogue", "ProductImage")
    extra = 1
    fields = ["original", "caption", "display_order"]


@admin.register(Product)
class ProductAdmin(JazzminTranslatableAdmin):
    """Product admin with Unfold UI, tabs, AI Enrich button, and full features.

    Tab Structure (logical order):
    1. General - title, UPC, structure, parent (core product identity)
    2. Description - full description with CKEditor + translations
    3. Categories - assigned categories with primary indicator
    4. Brand & Technologies - brand link + technology tags
    5. Product Type - ProductClass (determines available attributes)
    6. SEO Meta Tags - title, description, keywords

    Inlines (below tabs):
    - Variants (for parent products)
    - Attribute Values
    - Images

    Collapsible sections (at bottom):
    - Status (is_public, is_discountable)
    - Identifiers (canonical names, SKU, gender)
    - AI Enrichment
    - URL History
    - Metadata (timestamps)
    """

    form = ProductForm
    list_display = [
        "title",
        "upc",
        "product_class",
        "structure_badge",
        "primary_category_display",
        "ai_status_badge",
        "is_public",
    ]
    list_filter = [
        "product_class",
        "structure",
        "is_public",
        "is_discountable",
        "brand",
    ]
    search_fields = ["title", "upc", "canonical_model_name"]
    autocomplete_fields = ["parent"]
    raw_id_fields = ["brand"]
    filter_horizontal = ["technologies"]

    translatable_fields = ["title", "description"]
    exclude = ["translations", "category_meta"]

    readonly_fields = [
        "date_created",
        "date_updated",
        "ai_enrich_button",
        "url_history_display",
        "categories_display",
        "structure",
        "brand_with_link",
        "tech_links",
        "dealer_products_link",
    ]

    # Inlines appear after fieldsets - order matters for UX
    inlines = [ProductImageInline, ProductAttributeValueInline, ChildProductInline]

    # Fieldsets organized for logical workflow: identity → content → classification → SEO → metadata
    fieldsets = (
        # === TABS (main content editing) ===
        # Tab 1: General - Core product identity
        (
            "General",
            {
                "fields": ("title", "upc", "structure", "parent"),
                "classes": ("tab",),
                "description": "Basic product identification",
            },
        ),
        # Tab 2: Description - Main content (translatable)
        (
            "Description",
            {
                "fields": ("description",),
                "classes": ("tab",),
                "description": "Product description with rich text. Use 🇬🇧 toggle for English translation.",
            },
        ),
        # Tab 3: Categories
        (
            "Categories",
            {
                "fields": ("categories_display",),
                "classes": ("tab",),
                "description": "Product categories. First is primary unless set explicitly.",
            },
        ),
        # Tab 4: Brand & Technologies
        (
            "Brand & Technologies",
            {
                "fields": ("brand", "brand_with_link", "technologies", "tech_links"),
                "classes": ("tab",),
                "description": "Brand association and technology features",
            },
        ),
        # Tab 5: Product Type (determines attributes)
        (
            "Product Type",
            {
                "fields": ("product_class",),
                "classes": ("tab",),
                "description": "Product type determines available attributes. Change to edit attribute values.",
            },
        ),
        # Tab 6: SEO
        (
            "SEO Meta Tags",
            {
                "fields": ("meta_title", "meta_description", "meta_keywords"),
                "classes": ("tab",),
                "description": "Search engine optimization metadata",
            },
        ),
        # === COLLAPSIBLE SECTIONS (secondary info) ===
        # Status - commonly used, not collapsed
        (
            "Status",
            {
                "fields": ("is_public", "is_discountable"),
                "description": "Product visibility and discountability",
            },
        ),
        # Identifiers - reference codes
        (
            "Identifiers",
            {
                "fields": (
                    "canonical_model_name",
                    "canonical_variant",
                    "manufacturer_sku",
                    "gender",
                ),
                "classes": ("collapse",),
                "description": "Product codes and variant identification",
            },
        ),
        # AI Enrichment
        (
            "\U0001f916 AI Enrichment",
            {
                "fields": ("ai_enrich_button",),
                "classes": ("collapse",),
                "description": "Use Gardener AI to enhance product content automatically",
            },
        ),
        # Dealer Products linked to this canonical product
        (
            "Dealer Products",
            {
                "fields": ("dealer_products_link",),
                "classes": ("collapse",),
                "description": "Supplier products linked to this canonical product",
            },
        ),
        # URL History - for SEO tracking
        (
            "URL History",
            {
                "fields": ("url_history_display",),
                "classes": ("collapse",),
                "description": "Historical URLs for redirect management",
            },
        ),
        # Metadata - timestamps
        (
            "Metadata",
            {
                "fields": ("date_created", "date_updated"),
                "classes": ("collapse",),
                "description": "Automatic timestamps",
            },
        ),
    )

    class Media:
        js = ["https://unpkg.com/htmx.org@1.9.12"]
        css = {"all": ["admin/css/product_admin.css"]}

    def get_queryset(self, request):
        """Optimize queryset with related data."""
        return (
            super()
            .get_queryset(request)
            .select_related("product_class", "parent", "brand")
            .prefetch_related("categories", "technologies")
        )

    @admin.display(description="Structure")
    def structure_badge(self, obj):
        """Show product structure (standalone/parent/child)."""
        colors = {
            Product.STANDALONE: ("gray", "Single"),
            Product.PARENT: ("blue", "Parent"),
            Product.CHILD: ("purple", "Variant"),
        }
        color, label = colors.get(obj.structure, ("gray", obj.structure))
        return format_html(
            '<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium '
            'bg-{}-100 text-{}-800 dark:bg-{}-800 dark:text-{}-100">{}</span>',
            color,
            color,
            color,
            color,
            label,
        )

    @admin.display(description="AI")
    def ai_status_badge(self, obj):
        """Show AI enrichment status in list view."""
        extra = obj.extra_attrs or {}
        if extra.get("ai_enriched"):
            confidence = extra.get("ai_confidence", 0)
            return format_html(
                '<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium '
                'bg-green-100 text-green-800 dark:bg-green-800 dark:text-green-100">'
                "✓ {:.0%}</span>",
                confidence,
            )
        return format_html(
            '<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium '
            'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400">—</span>'
        )

    @admin.display(description="AI Enrichment")
    def ai_enrich_button(self, obj):
        """HTMX-powered AI Enrich button with OOB swaps."""
        if not obj.pk:
            return format_html(
                '<p class="text-sm text-gray-500 dark:text-gray-400">Save product first to enable AI enrichment</p>'
            )

        # Check current enrichment status
        extra = obj.extra_attrs or {}
        enriched_at = extra.get("ai_enriched_at", "")

        status_text = ""
        if enriched_at:
            status_text = format_html(
                '<p class="text-xs text-gray-500 dark:text-gray-400 mt-1">Last enriched: {}</p>',
                enriched_at[:16].replace("T", " "),
            )

        return format_html(
            """
            <div id="ai-enrich-container" class="space-y-2">
                <button type="button"
                    class="inline-flex items-center px-4 py-2 text-sm font-medium
                           text-white bg-gradient-to-r from-purple-600 to-blue-600
                           rounded-lg shadow-sm hover:from-purple-700 hover:to-blue-700
                           focus:outline-none focus:ring-2 focus:ring-offset-2
                           focus:ring-purple-500 transition-all duration-200
                           dark:from-purple-500 dark:to-blue-500"
                    hx-post="/api/ai/enrich-product/{pk}/"
                    hx-target="#ai-enrich-container"
                    hx-swap="innerHTML"
                    hx-indicator="#ai-spinner"
                    hx-confirm="Run AI enrichment? This will enhance title, description and extract attributes.">
                    <span id="ai-spinner" class="htmx-indicator mr-2">
                        <svg class="animate-spin h-4 w-4 text-white" xmlns="http://www.w3.org/2000/svg"
                             fill="none" viewBox="0 0 24 24">
                            <circle class="opacity-25" cx="12" cy="12" r="10"
                                    stroke="currentColor" stroke-width="4"></circle>
                            <path class="opacity-75" fill="currentColor"
                                  d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4zm2 5.291A7.962 7.962 0 014 12H0c0 3.042 1.135 5.824 3 7.938l3-2.647z"></path>
                        </svg>
                    </span>
                    🤖 AI Enrich
                </button>
                <p class="text-xs text-gray-500 dark:text-gray-400">
                    Powered by Gardener AI Agent
                </p>
                {status}
            </div>
        """,
            pk=obj.pk,
            status=status_text,
        )

    @admin.display(description="Primary Category")
    def primary_category_display(self, obj):
        """Display the primary category in admin list."""
        primary = obj.primary_category
        if primary:
            return primary.name
        return "—"

    @admin.display(description="Categories")
    def categories_display(self, obj):
        """Display all categories with primary marked."""
        categories = list(obj.categories.all())
        if not categories:
            return format_html('<span class="text-gray-500 dark:text-gray-400">No categories assigned</span>')

        primary = obj.primary_category
        lines = []
        for cat in categories:
            if primary and cat.id == primary.id:
                lines.append(
                    format_html(
                        '<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium '
                        'bg-blue-100 text-blue-800 dark:bg-blue-800 dark:text-blue-100 mr-1">'
                        "★ {} (primary)</span>",
                        cat.name,
                    )
                )
            else:
                lines.append(
                    format_html(
                        '<span class="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium '
                        'bg-gray-100 text-gray-600 dark:bg-gray-700 dark:text-gray-400 mr-1">'
                        "• {}</span>",
                        cat.name,
                    )
                )

        return format_html(
            '<div class="flex flex-wrap gap-1">{}</div>',
            format_html("".join(str(line) for line in lines)),
        )

    @admin.display(description="Brand (Wiki)")
    def brand_with_link(self, obj):
        """Clickable link to brand in Wagtail snippets."""
        if not obj.brand:
            return format_html('<span style="color:#999;">No brand assigned</span>')
        wagtail_url = f"/admin/snippets/src_wiki/brand/edit/{obj.brand.pk}/"
        return format_html(
            '<a href="{}" target="_blank" style="font-weight:bold;">{} ↗</a>',
            wagtail_url,
            obj.brand.name,
        )

    @admin.display(description="Technologies (Wiki)")
    def tech_links(self, obj):
        """Clickable links to technologies in Wagtail snippets."""
        techs = list(obj.technologies.all())
        if not techs:
            return format_html('<span style="color:#999;">No technologies</span>')
        links = []
        for t in techs:
            url = f"/admin/snippets/src_wiki/technology/edit/{t.pk}/"
            links.append(
                format_html(
                    '<a href="{}" target="_blank" '
                    'style="display:inline-block;background:#e8f0fe;color:#1a73e8;'
                    'padding:2px 8px;border-radius:4px;margin:2px;font-size:12px;">'
                    "{} ↗</a>",
                    url,
                    t.name,
                )
            )
        return format_html("".join(str(link) for link in links))

    @admin.display(description="Linked Dealer Products")
    def dealer_products_link(self, obj):
        """Show dealer products linked to this canonical product."""
        if not obj.pk:
            return "-"
        count = obj.dealer_products.count()
        if count == 0:
            return format_html(
                '<span style="color:#999;">No dealer products linked</span> '
                '<a href="/django-admin/harvester/dealerproduct/matching/" '
                'style="margin-left:8px;">Go to Matching →</a>'
            )
        url = f"/django-admin/harvester/dealerproduct/?canonical_product__id__exact={obj.pk}"
        return format_html(
            '<a href="{}">{} dealer product(s)</a> '
            '<a href="/django-admin/harvester/dealerproduct/matching/" '
            'style="margin-left:8px;">Matching Dashboard →</a>',
            url,
            count,
        )

    @admin.display(description="URL History")
    def url_history_display(self, obj):
        """Display URL history for redirects."""
        history = obj.get_url_history()
        if not history:
            return "No URL history"

        lines = []
        for entry in history[-5:]:  # Show last 5
            lines.append(f"• {entry.get('path', '?')} ({entry.get('moved_at', '?')[:10]})")

        if len(history) > 5:
            lines.append(f"... and {len(history) - 5} more")

        return "\n".join(lines)

    actions = ["set_first_category_as_primary", "enrich_selected_products"]

    @admin.action(description="Set first category as primary")
    def set_first_category_as_primary(self, request, queryset):
        """Bulk action: set first category as primary for selected products."""
        updated = 0
        for product in queryset:
            first_cat = product.categories.first()
            if first_cat:
                product.category_meta["primary_id"] = first_cat.id
                product.save(update_fields=["category_meta"])
                updated += 1

        self.message_user(request, f"Set primary category for {updated} products.")

    @admin.action(description="🤖 Enrich with AI")
    def enrich_selected_products(self, request, queryset):
        """Bulk action: enrich selected products with AI."""
        # TODO: Implement bulk enrichment via Huey background task
        self.message_user(
            request,
            f"Bulk AI enrichment for {queryset.count()} products is coming soon. "
            "Use individual AI Enrich button for now.",
            level="warning",
        )


# =============================================================================
# PatchAuditLog Admin
# =============================================================================


class PatchAuditLogInline(admin.TabularInline):
    """Inline audit log on Product change form."""

    model = PatchAuditLog
    extra = 0
    readonly_fields = [
        "patch_type",
        "field_name",
        "old_value",
        "new_value",
        "confidence",
        "applied_by",
        "applied_at",
        "user",
    ]
    can_delete = False
    max_num = 0

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(PatchAuditLog)
class PatchAuditLogAdmin(admin.ModelAdmin):
    """Read-only audit log for AI and manual patches."""

    list_display = [
        "product_link",
        "patch_type",
        "field_name",
        "applied_by",
        "confidence_display",
        "user",
        "applied_at",
    ]
    list_filter = ["patch_type", "applied_by", "applied_at"]
    search_fields = ["product__title", "product__upc", "field_name"]
    readonly_fields = [
        "product",
        "user",
        "patch_type",
        "field_name",
        "old_value",
        "new_value",
        "confidence",
        "sources",
        "applied_at",
        "applied_by",
    ]
    date_hierarchy = "applied_at"
    ordering = ["-applied_at"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description="Product")
    def product_link(self, obj):
        return format_html(
            '<a href="/django-admin/catalogue/product/{}/change/">{}</a>',
            obj.product_id,
            obj.product,
        )

    @admin.display(description="Confidence")
    def confidence_display(self, obj):
        if obj.confidence is None:
            return "—"
        return f"{obj.confidence:.0%}"
