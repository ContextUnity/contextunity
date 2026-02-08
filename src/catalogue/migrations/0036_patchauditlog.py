from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("catalogue", "0035_pg_search_indexes"),
    ]

    operations = [
        migrations.CreateModel(
            name="PatchAuditLog",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "patch_type",
                    models.CharField(
                        db_index=True,
                        help_text="E.g. CATALOG_PATCH_TITLE, CATALOG_PATCH_DESCRIPTION",
                        max_length=50,
                    ),
                ),
                ("field_name", models.CharField(max_length=100)),
                ("old_value", models.TextField(blank=True)),
                ("new_value", models.TextField(blank=True)),
                ("confidence", models.FloatField(blank=True, null=True)),
                (
                    "sources",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Provenance: which agent/tool produced the patch",
                    ),
                ),
                ("applied_at", models.DateTimeField(auto_now_add=True)),
                (
                    "applied_by",
                    models.CharField(
                        choices=[
                            ("user", "User"),
                            ("auto", "Auto-applied"),
                            ("ai", "AI Agent"),
                        ],
                        default="user",
                        max_length=20,
                    ),
                ),
                (
                    "product",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="patch_audit_logs",
                        to="catalogue.product",
                    ),
                ),
                (
                    "user",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "db_table": "catalogue_patch_audit_log",
                "ordering": ["-applied_at"],
                "indexes": [
                    models.Index(
                        fields=["product", "-applied_at"],
                        name="catalogue_p_product_idx",
                    ),
                    models.Index(
                        fields=["patch_type"],
                        name="catalogue_p_patch_t_idx",
                    ),
                ],
            },
        ),
    ]
