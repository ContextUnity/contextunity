from django import forms
from django.contrib import admin
from django.utils.html import format_html
from django_ckeditor_5.widgets import CKEditor5Widget
from oscar.core.loading import get_model

from .mixins import JazzminTranslatableAdmin

Product = get_model("catalogue", "Product")
ProductAttributeValue = get_model("catalogue", "ProductAttributeValue")


class ProductForm(forms.ModelForm):
    """Form with CKEditor for description and SEO fields."""

    description = forms.CharField(widget=CKEditor5Widget(), required=False, label="Description")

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
            extra = self.instance.extra_attrs or {}
            seo = extra.get("seo", {})
            self.fields["meta_title"].initial = seo.get("title", "")
            self.fields["meta_description"].initial = seo.get("description", "")
            self.fields["meta_keywords"].initial = seo.get("keywords", "")

    def save(self, commit=True):
        instance = super().save(commit=False)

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
    """Product admin with Unfold UI, tabs, AI Enrich button, and full features."""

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

    inlines = [ProductImageInline, ProductAttributeValueInline, ChildProductInline]

    fieldsets = (
        (
            "General",
            {
                "fields": ("title", "upc", "structure", "parent"),
                "classes": ("tab",),
                "description": "Basic product identification",
            },
        ),
        (
            "Description",
            {
                "fields": ("description",),
                "classes": ("tab",),
                "description": "Product description with rich text. Use 🇬🇧 toggle for English translation.",
            },
        ),
        (
            "Categories",
            {
                "fields": ("categories_display",),
                "classes": ("tab",),
                "description": "Product categories. First is primary unless set explicitly.",
            },
        ),
        (
            "Brand & Technologies",
            {
                "fields": ("brand", "brand_with_link", "technologies", "tech_links"),
                "classes": ("tab",),
                "description": "Brand association and technology features",
            },
        ),
        (
            "Product Type",
            {
                "fields": ("product_class",),
                "classes": ("tab",),
                "description": "Product type determines available attributes. Change to edit attribute values.",
            },
        ),
        (
            "SEO Meta Tags",
            {
                "fields": ("meta_title", "meta_description", "meta_keywords"),
                "classes": ("tab",),
                "description": "Search engine optimization metadata",
            },
        ),
        (
            "Status",
            {
                "fields": ("is_public", "is_discountable"),
                "description": "Product visibility and discountability",
            },
        ),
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
        (
            "\U0001f916 AI Enrichment",
            {
                "fields": ("ai_enrich_button",),
                "classes": ("collapse",),
                "description": "Use Gardener AI to enhance product content automatically",
            },
        ),
        (
            "Dealer Products",
            {
                "fields": ("dealer_products_link",),
                "classes": ("collapse",),
                "description": "Supplier products linked to this canonical product",
            },
        ),
        (
            "URL History",
            {
                "fields": ("url_history_display",),
                "classes": ("collapse",),
                "description": "Historical URLs for redirect management",
            },
        ),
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
        return (
            super()
            .get_queryset(request)
            .select_related("product_class", "parent", "brand")
            .prefetch_related("categories", "technologies")
        )

    @admin.display(description="Structure")
    def structure_badge(self, obj):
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
        if not obj.pk:
            return format_html(
                '<p class="text-sm text-gray-500 dark:text-gray-400">Save product first to enable AI enrichment</p>'
            )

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
        primary = obj.primary_category
        if primary:
            return primary.name
        return "—"

    @admin.display(description="Categories")
    def categories_display(self, obj):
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
        history = obj.get_url_history()
        if not history:
            return "No URL history"

        lines = []
        for entry in history[-5:]:
            lines.append(f"• {entry.get('path', '?')} ({entry.get('moved_at', '?')[:10]})")

        if len(history) > 5:
            lines.append(f"... and {len(history) - 5} more")

        return "\n".join(lines)

    actions = ["set_first_category_as_primary", "enrich_selected_products"]

    @admin.action(description="Set first category as primary")
    def set_first_category_as_primary(self, request, queryset):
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
        self.message_user(
            request,
            f"Bulk AI enrichment for {queryset.count()} products is coming soon. "
            "Use individual AI Enrich button for now.",
            level="warning",
        )
