from django.db import models


class Taxonomy(models.Model):
    """Registry of synchronized taxonomy files to Brain."""

    key = models.CharField(max_length=100, unique=True, help_text="e.g. categories, colors, sizes")
    name = models.CharField(max_length=255)
    brain_unit_id = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        help_text="Last successfully synced Unit ID from Brain",
    )
    last_sync_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "harvester_taxonomy"
        verbose_name_plural = "Taxonomies"

    def __str__(self):
        return self.name


class TaxonomyTerm(models.Model):
    """
    Canonical taxonomy term (e.g. 'navy', 'tents', 'XL').
    Populated from Brain/YAMLs initially, then managed in Admin.
    """

    DOMAIN_CHOICES = [
        ("colors", "Colors"),
        ("sizes", "Sizes"),
        ("categories", "Categories"),
        ("brands", "Brands"),
    ]

    domain = models.CharField(max_length=50, choices=DOMAIN_CHOICES, db_index=True)
    slug = models.CharField(max_length=255, db_index=True, help_text="Canonical code (e.g. 'navy')")
    name = models.CharField(max_length=255, help_text="Human readable name")

    # Metadata for LLM context (e.g. "Also known as Dark Blue")
    description = models.TextField(blank=True)

    class Meta:
        db_table = "harvester_taxonomy_term"
        unique_together = ("domain", "slug")
        ordering = ["domain", "name"]

    def __str__(self):
        return f"[{self.domain}] {self.name} ({self.slug})"


class TaxonomyMapping(models.Model):
    """
    Mapping rule: Raw String -> Canonical Term.
    Used for normalization.
    """

    term = models.ForeignKey(TaxonomyTerm, on_delete=models.CASCADE, related_name="mappings")
    raw_value = models.CharField(
        max_length=500,
        db_index=True,
        help_text="Input string from supplier (normalized lowercase)",
    )

    SOURCE_CHOICES = [
        ("manual", "Manual"),
        ("llm", "LLM Proposal"),
        ("yaml", "YAML Import"),
        ("system", "System"),
    ]
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default="system")
    is_approved = models.BooleanField(default=True, help_text="Only approved mappings are used in production")
    confidence = models.FloatField(default=1.0)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "harvester_taxonomy_mapping"
        unique_together = ("term", "raw_value")

    def __str__(self):
        return f"'{self.raw_value}' -> {self.term.slug}"
