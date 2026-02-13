# Generated manually for rename TechnologyCategory -> TechnologyType

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("src_wiki", "0012_hybrid_snippet_page"),
    ]

    operations = [
        # Step 1: Rename model first
        migrations.RenameModel(
            old_name="TechnologyCategory",
            new_name="TechnologyType",
        ),
        # Step 2: Rename field on Technology
        migrations.RenameField(
            model_name="technology",
            old_name="category",
            new_name="type",
        ),
        # Step 3: Rename TechnologyCategoryPage to TechnologyTypePage
        migrations.RenameModel(
            old_name="TechnologyCategoryPage",
            new_name="TechnologyTypePage",
        ),
        # Step 4: Rename field category -> tech_type on TechnologyTypePage
        migrations.RenameField(
            model_name="technologytypepage",
            old_name="category",
            new_name="tech_type",
        ),
        # Step 5: Update meta options
        migrations.AlterModelOptions(
            name="technologytype",
            options={
                "ordering": ["name"],
                "verbose_name": "Technology Type",
                "verbose_name_plural": "Technology Types",
            },
        ),
        migrations.AlterModelOptions(
            name="technologytypepage",
            options={"verbose_name": "Technology Type Page"},
        ),
    ]
