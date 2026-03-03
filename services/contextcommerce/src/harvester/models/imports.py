from django.db import models

from .dealer import Dealer


class ImportPayload(models.Model):
    """
    Stores raw import payloads with content-based deduplication.
    Multiple ImportRaw records can reference the same payload if content is identical.
    """

    content_hash = models.CharField(max_length=64, unique=True)
    payload = models.JSONField(default=dict)
    size_bytes = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "harvester_import_payload"
        managed = False  # Table already exists in DB

    def __str__(self):
        return f"Payload {self.id} ({self.size_bytes} bytes)"


class ImportRaw(models.Model):
    """
    Tracks raw imports from dealers with content-based deduplication.
    Links to ImportPayload for actual data storage.
    """

    dealer = models.ForeignKey(Dealer, on_delete=models.CASCADE, related_name="imports")
    source = models.CharField(max_length=100, help_text="Source identifier e.g. 'supplier:stock'")
    payload = models.ForeignKey(
        ImportPayload,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="imports",
        db_column="payload_id",
    )
    row_count = models.IntegerField(null=True, blank=True, help_text="Number of rows in payload")

    STATUS_CHOICES = [
        ("new", "New"),
        ("ok", "OK"),
        ("duplicate", "Duplicate"),
        ("transformed", "Transformed"),
        ("error", "Error"),
    ]
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="new", db_index=True)

    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    last_comment = models.TextField(blank=True)

    class Meta:
        db_table = "harvester_import_raw"
        managed = False  # Table already exists in DB

    def __str__(self):
        return f"{self.dealer.code}:{self.source} @ {self.received_at.strftime('%Y-%m-%d %H:%M')}"

    @property
    def content_hash(self):
        """Get content hash from linked payload."""
        return self.payload.content_hash if self.payload else None

    @property
    def size_bytes(self):
        """Get size from linked payload."""
        return self.payload.size_bytes if self.payload else 0
