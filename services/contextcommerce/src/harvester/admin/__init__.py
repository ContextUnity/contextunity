from django.contrib import admin

from .brand import BrandAdmin, CountryAdmin
from .dealer import DealerAdmin, DealerPriceColumnAdmin
from .import_raw import ImportRawAdmin
from .product import DealerProductAdmin, DealerStockHistAdmin
from .sync import HoroshopProductSyncStatusAdmin, HoroshopSyncConfigAdmin, HoroshopSyncLogAdmin
from .taxonomy import TaxonomyAdmin, TaxonomyMappingAdmin, TaxonomyTermAdmin

admin.site.site_header = "ContextCommerce PIM"
admin.site.site_title = "PIM Admin"
admin.site.index_title = "Product Information Management"

__all__ = [
    "DealerAdmin",
    "BrandAdmin",
    "CountryAdmin",
    "DealerProductAdmin",
    "TaxonomyAdmin",
    "DealerPriceColumnAdmin",
    "DealerStockHistAdmin",
    "ImportRawAdmin",
    "TaxonomyTermAdmin",
    "TaxonomyMappingAdmin",
    "HoroshopSyncConfigAdmin",
    "HoroshopSyncLogAdmin",
    "HoroshopProductSyncStatusAdmin",
]
