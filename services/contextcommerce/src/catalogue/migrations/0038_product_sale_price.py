"""
Add sale_price DecimalField to Product and migrate data from extra_attrs.

Standardizes pricing semantics across the system:
- StockRecord.price = retail price (what customer normally pays)
- Product.sale_price = discounted price (lower, when on promotion)

Previously, the sale/old price was stored as extra_attrs["old_price"] JSON key.
This migration:
1. Adds native sale_price column
2. Moves existing extra_attrs["old_price"] values to the new column
3. Cleans up the JSON key
"""

from django.db import migrations, models


def migrate_old_price_to_sale_price(apps, schema_editor):
    """Move extra_attrs['old_price'] to the new sale_price column."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE catalogue_product
            SET sale_price = (extra_attrs->>'old_price')::numeric,
                extra_attrs = extra_attrs - 'old_price'
            WHERE extra_attrs ? 'old_price'
        """)
        count = cursor.rowcount

    if count:
        print(
            f"  Migrated {count} products: extra_attrs['old_price'] → sale_price column"
        )


def reverse_sale_price_to_old_price(apps, schema_editor):
    """Reverse: move sale_price back to extra_attrs['old_price']."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("""
            UPDATE catalogue_product
            SET extra_attrs = extra_attrs || jsonb_build_object('old_price', sale_price),
                sale_price = NULL
            WHERE sale_price IS NOT NULL
        """)


class Migration(migrations.Migration):
    dependencies = [
        ("catalogue", "0037_category_slug_history_image_url"),
    ]

    operations = [
        migrations.AddField(
            model_name="product",
            name="sale_price",
            field=models.DecimalField(
                blank=True,
                decimal_places=2,
                help_text="Discounted price (lower than retail). When set, retail price is shown crossed out.",
                max_digits=12,
                null=True,
                verbose_name="Sale Price",
            ),
        ),
        migrations.RunPython(
            migrate_old_price_to_sale_price,
            reverse_sale_price_to_old_price,
        ),
    ]
