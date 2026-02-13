"""
Migration to add PostgreSQL extensions and GIN indexes for Full-Text Search.

This enables:
- pg_trgm extension for trigram similarity (typo tolerance)
- btree_gin extension for combined indexes
- GIN indexes on title and upc for fast text search
"""
from django.contrib.postgres.operations import (
    BtreeGinExtension,
    TrigramExtension,
)
from django.contrib.postgres.indexes import GinIndex
from django.db import migrations


class Migration(migrations.Migration):
    
    dependencies = [
        ('catalogue', '0034_i18n_external_ids'),
    ]
    
    operations = [
        # Enable required PostgreSQL extensions
        TrigramExtension(),
        BtreeGinExtension(),
        
        # Add GIN indexes for trigram similarity on title
        migrations.AddIndex(
            model_name='product',
            index=GinIndex(
                fields=['title'],
                name='product_title_trgm_gin',
                opclasses=['gin_trgm_ops'],
            ),
        ),
        
        # Add GIN index for UPC search
        migrations.AddIndex(
            model_name='product',
            index=GinIndex(
                fields=['upc'],
                name='product_upc_trgm_gin',
                opclasses=['gin_trgm_ops'],
            ),
        ),
    ]
