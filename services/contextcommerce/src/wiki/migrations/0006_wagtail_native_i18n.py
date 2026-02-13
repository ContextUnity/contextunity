# Generated manually for Wagtail i18n support

import uuid
from django.db import migrations, models
import django.db.models.deletion


def generate_unique_translation_keys_brand(apps, schema_editor):
    """Generate unique translation_key for each existing Brand."""
    Brand = apps.get_model("src_wiki", "Brand")
    for brand in Brand.objects.all():
        brand.translation_key = uuid.uuid4()
        brand.save(update_fields=["translation_key"])


def generate_unique_translation_keys_tech(apps, schema_editor):
    """Generate unique translation_key for each existing Technology."""
    Technology = apps.get_model("src_wiki", "Technology")
    for tech in Technology.objects.all():
        tech.translation_key = uuid.uuid4()
        tech.save(update_fields=["translation_key"])


def generate_unique_translation_keys_cat(apps, schema_editor):
    """Generate unique translation_key for each existing TechnologyCategory."""
    TechnologyCategory = apps.get_model("src_wiki", "TechnologyCategory")
    for cat in TechnologyCategory.objects.all():
        cat.translation_key = uuid.uuid4()
        cat.save(update_fields=["translation_key"])


class Migration(migrations.Migration):
    dependencies = [
        ("wagtailcore", "0094_alter_page_locale"),
        ("src_wiki", "0005_restore_richtext"),
    ]

    operations = [
        # Step 1: Add locale field with default (will point to English locale id=1)
        migrations.AddField(
            model_name="brand",
            name="locale",
            field=models.ForeignKey(
                default=1,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="wagtailcore.locale",
                editable=False,
            ),
            preserve_default=False,
        ),
        # Add translation_key with temp default
        migrations.AddField(
            model_name="brand",
            name="translation_key",
            field=models.UUIDField(default=uuid.uuid4, editable=False),
        ),
        # Generate unique translation keys for existing records
        migrations.RunPython(
            generate_unique_translation_keys_brand, migrations.RunPython.noop
        ),
        # Same for TechnologyCategory
        migrations.AddField(
            model_name="technologycategory",
            name="locale",
            field=models.ForeignKey(
                default=1,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="wagtailcore.locale",
                editable=False,
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="technologycategory",
            name="translation_key",
            field=models.UUIDField(default=uuid.uuid4, editable=False),
        ),
        migrations.RunPython(
            generate_unique_translation_keys_cat, migrations.RunPython.noop
        ),
        # Same for Technology
        migrations.AddField(
            model_name="technology",
            name="locale",
            field=models.ForeignKey(
                default=1,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="wagtailcore.locale",
                editable=False,
            ),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="technology",
            name="translation_key",
            field=models.UUIDField(default=uuid.uuid4, editable=False),
        ),
        migrations.RunPython(
            generate_unique_translation_keys_tech, migrations.RunPython.noop
        ),
        # Step 2: Remove unique constraints from name/slug
        migrations.AlterField(
            model_name="brand",
            name="name",
            field=models.CharField(db_index=True, max_length=255, verbose_name="Name"),
        ),
        migrations.AlterField(
            model_name="brand",
            name="slug",
            field=models.SlugField(max_length=255, verbose_name="Slug"),
        ),
        migrations.AlterField(
            model_name="technologycategory",
            name="name",
            field=models.CharField(max_length=100, verbose_name="Name"),
        ),
        migrations.AlterField(
            model_name="technologycategory",
            name="slug",
            field=models.SlugField(max_length=100, verbose_name="Slug"),
        ),
        migrations.AlterField(
            model_name="technology",
            name="name",
            field=models.CharField(db_index=True, max_length=255, verbose_name="Name"),
        ),
        migrations.AlterField(
            model_name="technology",
            name="slug",
            field=models.SlugField(max_length=255, verbose_name="Slug"),
        ),
        migrations.AlterField(
            model_name="technology",
            name="external_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                max_length=64,
                null=True,
                verbose_name="External ID",
            ),
        ),
        # Step 3: Remove old translations JSONField
        migrations.RemoveField(
            model_name="technology",
            name="translations",
        ),
        migrations.RemoveField(
            model_name="technologycategory",
            name="translations",
        ),
        # Step 4: Add unique_together constraints LAST
        migrations.AlterUniqueTogether(
            name="brand",
            unique_together={("translation_key", "locale"), ("locale", "slug")},
        ),
        migrations.AlterUniqueTogether(
            name="technologycategory",
            unique_together={("translation_key", "locale"), ("locale", "slug")},
        ),
        migrations.AlterUniqueTogether(
            name="technology",
            unique_together={("translation_key", "locale"), ("locale", "slug")},
        ),
    ]
