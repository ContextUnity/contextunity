"""
Add enrichment JSON field and NER fields to DealerProduct.

Single enrichment field with per-task status:
{
  "taxonomy": {"status": "done", "result": {...}},
  "ner": {"status": "pending"},
  "params": {"status": "done", "result": {...}},
  "tech": {"status": "pending"},
  "kg": {"status": "done", "relations": [...]}
}
"""

from django.db import migrations, models


class Migration(migrations.Migration):
    """
    DealerProduct enrichment fields.
    """

    dependencies = [
        ("harvester", "0010_importpayload_alter_importraw_options_and_more"),
    ]

    operations = [
        # 1. Add single enrichment JSON field
        migrations.AddField(
            model_name="dealerproduct",
            name="enrichment",
            field=models.JSONField(
                default=dict,
                blank=True,
                help_text="Enrichment status and results per task: taxonomy, ner, params, tech, kg",
            ),
        ),
        # 2. Add enrichment trace ID
        migrations.AddField(
            model_name="dealerproduct",
            name="enrichment_trace_id",
            field=models.CharField(
                max_length=100,
                blank=True,
                db_index=True,
                help_text="ContextUnit trace ID",
            ),
        ),
        # 3. Add NER result fields
        migrations.AddField(
            model_name="dealerproduct",
            name="product_type",
            field=models.CharField(
                max_length=100,
                blank=True,
                help_text="Product type: jacket, sleeping bag, backpack, etc.",
            ),
        ),
        migrations.AddField(
            model_name="dealerproduct",
            name="model_name",
            field=models.CharField(
                max_length=100, blank=True, help_text="Extracted model name"
            ),
        ),
        # 4. Update status choices to include approval workflow
        migrations.AlterField(
            model_name="dealerproduct",
            name="status",
            field=models.CharField(
                max_length=20,
                choices=[
                    ("raw", "Raw"),
                    ("enriching", "Enriching"),
                    ("enriched", "Enriched"),
                    ("pending_approval", "Pending Approval"),
                    ("approved", "Approved"),
                    ("matched", "Matched"),
                    ("pushed", "Pushed to Catalog"),
                    ("manual_review", "Manual Review"),
                    ("ignored", "Ignored"),
                ],
                default="raw",
                db_index=True,
            ),
        ),
        # 5. Add GIN index for enrichment JSON queries
        migrations.RunSQL(
            sql="""
                CREATE INDEX IF NOT EXISTS idx_dealerproduct_enrichment_gin 
                ON harvester_dealer_product USING GIN (enrichment);
            """,
            reverse_sql="DROP INDEX IF EXISTS idx_dealerproduct_enrichment_gin;",
        ),
    ]
