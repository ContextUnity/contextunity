from django.contrib import admin

from ..models import Brand, Country, DealerProduct


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ["name", "country", "product_count"]
    search_fields = ["name"]
    list_filter = ["country"]
    autocomplete_fields = ["country"]

    def product_count(self, obj):
        return DealerProduct.objects.filter(brand=obj).count()

    product_count.short_description = "Products"


@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ["name", "code"]
    search_fields = ["name", "code"]
