"""Django Admin for Oscar catalogue models with translation support.

Provides inline translation toggles (🇬🇧/📝) for translatable fields.
Rich text editing for description fields via CKEditor.
"""

from django import forms
from django.contrib import admin
from django_ckeditor_5.widgets import CKEditor5Widget

from oscar.core.loading import get_model

from src.core.translations_admin import TranslatableModelAdmin

Category = get_model('catalogue', 'Category')
Product = get_model('catalogue', 'Product')
ProductClass = get_model('catalogue', 'ProductClass')
ProductAttribute = get_model('catalogue', 'ProductAttribute')
AttributeOptionGroup = get_model('catalogue', 'AttributeOptionGroup')
AttributeOption = get_model('catalogue', 'AttributeOption')


# Unregister default Oscar admins if they exist
for model in [Category, Product, ProductClass, ProductAttribute, AttributeOptionGroup, AttributeOption]:
    try:
        admin.site.unregister(model)
    except admin.sites.NotRegistered:
        pass


class CategoryForm(forms.ModelForm):
    """Form with CKEditor for description."""
    description = forms.CharField(widget=CKEditor5Widget(), required=False)
    
    class Meta:
        model = Category
        fields = '__all__'


@admin.register(Category)
class CategoryAdmin(TranslatableModelAdmin):
    """Category admin with translation toggle for name/description/slug."""
    form = CategoryForm
    list_display = ['name', 'slug', 'depth']
    search_fields = ['name']
    prepopulated_fields = {'slug': ('name',)}
    
    translatable_fields = ['name', 'description', 'slug']
    exclude = ['translations']


@admin.register(ProductClass)
class ProductClassAdmin(TranslatableModelAdmin):
    """ProductClass admin with translation toggle."""
    list_display = ['name', 'requires_shipping', 'track_stock']
    search_fields = ['name']
    
    translatable_fields = ['name']
    exclude = ['translations']


@admin.register(ProductAttribute)
class ProductAttributeAdmin(TranslatableModelAdmin):
    """ProductAttribute admin with translation toggle."""
    list_display = ['name', 'code', 'product_class', 'type']
    list_filter = ['product_class', 'type']
    search_fields = ['name', 'code']
    
    translatable_fields = ['name']
    exclude = ['translations']


@admin.register(AttributeOptionGroup)
class AttributeOptionGroupAdmin(TranslatableModelAdmin):
    """AttributeOptionGroup admin with translation toggle."""
    list_display = ['name']
    search_fields = ['name']
    
    translatable_fields = ['name']
    exclude = ['translations']


@admin.register(AttributeOption)
class AttributeOptionAdmin(TranslatableModelAdmin):
    """AttributeOption admin with translation toggle."""
    list_display = ['option', 'group']
    list_filter = ['group']
    search_fields = ['option']
    
    translatable_fields = ['option']
    exclude = ['translations']


class ProductForm(forms.ModelForm):
    """Form with CKEditor for description."""
    description = forms.CharField(widget=CKEditor5Widget(), required=False)
    
    class Meta:
        model = Product
        fields = '__all__'


@admin.register(Product)
class ProductAdmin(TranslatableModelAdmin):
    """Product admin with translation toggle and primary category management.
    
    Features:
    - Translation toggles for title/description
    - Primary category display in list
    - Category management actions
    
    Note: Categories are managed via Oscar Dashboard or ProductCategory inline,
    not directly in this admin (Oscar uses through model).
    """
    form = ProductForm
    list_display = ['title', 'upc', 'product_class', 'primary_category_display', 'categories_count', 'is_public']
    list_filter = ['product_class', 'is_public', 'is_discountable']
    search_fields = ['title', 'upc']
    
    translatable_fields = ['title', 'description']
    # category_meta managed via methods, categories via Oscar Dashboard
    exclude = ['translations', 'category_meta']
    
    readonly_fields = ['date_created', 'date_updated', 'url_history_display', 'categories_display']
    
    fieldsets = (
        (None, {
            'fields': ('title', 'upc', 'product_class', 'description')
        }),
        ('Categories', {
            'fields': ('categories_display',),
            'description': 'Manage categories in Oscar Dashboard. First category is primary unless set explicitly.'
        }),
        ('Brand & Technologies', {
            'fields': ('brand', 'technologies'),
        }),
        ('Status', {
            'fields': ('is_public', 'is_discountable'),
        }),
        ('URL History', {
            'fields': ('url_history_display',),
            'classes': ('collapse',),
        }),
        ('Metadata', {
            'fields': ('date_created', 'date_updated'),
            'classes': ('collapse',),
        }),
    )
    
    @admin.display(description='Primary Category')
    def primary_category_display(self, obj):
        """Display the primary category in admin list."""
        primary = obj.primary_category
        if primary:
            return primary.name
        return '—'
    
    @admin.display(description='#')
    def categories_count(self, obj):
        """Display count of categories."""
        return obj.categories.count()
    
    @admin.display(description='Categories')
    def categories_display(self, obj):
        """Display all categories with primary marked."""
        from django.utils.html import format_html
        
        categories = list(obj.categories.all())
        if not categories:
            return 'No categories assigned'
        
        primary = obj.primary_category
        lines = []
        for cat in categories:
            if primary and cat.id == primary.id:
                lines.append(f'<strong>★ {cat.name}</strong> (primary)')
            else:
                lines.append(f'• {cat.name}')
        
        return format_html('<br>'.join(lines))
    
    @admin.display(description='URL History')
    def url_history_display(self, obj):
        """Display URL history for redirects."""
        history = obj.get_url_history()
        if not history:
            return 'No URL history'
        
        lines = []
        for entry in history[-5:]:  # Show last 5
            lines.append(f"• {entry.get('path', '?')} ({entry.get('moved_at', '?')[:10]})")
        
        if len(history) > 5:
            lines.append(f"... and {len(history) - 5} more")
        
        return '\n'.join(lines)
    
    actions = ['set_first_category_as_primary']
    
    @admin.action(description='Set first category as primary')
    def set_first_category_as_primary(self, request, queryset):
        """Bulk action: set first category as primary for selected products."""
        updated = 0
        for product in queryset:
            first_cat = product.categories.first()
            if first_cat:
                product.category_meta['primary_id'] = first_cat.id
                product.save(update_fields=['category_meta'])
                updated += 1
        
        self.message_user(request, f'Set primary category for {updated} products.')
