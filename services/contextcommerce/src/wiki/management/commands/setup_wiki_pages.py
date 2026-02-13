"""Initialize Wiki page structure in Wagtail.

Creates:
- BrandIndexPage under home
- TechnologyIndexPage under home

Usage:
    python manage.py setup_wiki_pages
"""

from django.core.management.base import BaseCommand
from wagtail.models import Page

from src.wiki.models import BrandIndexPage, TechnologyIndexPage


class Command(BaseCommand):
    help = "Initialize Wiki page structure (Brand Index, Technology Index)"

    def handle(self, *args, **options):
        # Find home page
        home = Page.objects.filter(depth=2).first()
        if not home:
            self.stderr.write(self.style.ERROR("No home page found!"))
            return

        self.stdout.write(f"Home page: {home.title} (id={home.id})")

        # Create BrandIndexPage if not exists
        if not BrandIndexPage.objects.exists():
            brand_index = BrandIndexPage(
                title="Бренди",
                slug="brands",
                intro="Каталог брендів outdoor спорядження",
            )
            home.add_child(instance=brand_index)
            brand_index.save_revision().publish()
            self.stdout.write(
                self.style.SUCCESS(f"✅ Created BrandIndexPage: {brand_index.url}")
            )
        else:
            brand_index = BrandIndexPage.objects.first()
            self.stdout.write(f"BrandIndexPage already exists: {brand_index.url}")

        # Create TechnologyIndexPage if not exists
        if not TechnologyIndexPage.objects.exists():
            tech_index = TechnologyIndexPage(
                title="Технології",
                slug="technologies",
                intro="Енциклопедія технологій та матеріалів",
            )
            home.add_child(instance=tech_index)
            tech_index.save_revision().publish()
            self.stdout.write(
                self.style.SUCCESS(f"✅ Created TechnologyIndexPage: {tech_index.url}")
            )
        else:
            tech_index = TechnologyIndexPage.objects.first()
            self.stdout.write(f"TechnologyIndexPage already exists: {tech_index.url}")

        self.stdout.write(self.style.SUCCESS("\nWiki structure initialized!"))
