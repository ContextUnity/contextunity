from django.db import models


class Dealer(models.Model):
    name = models.CharField(max_length=255)
    code = models.CharField(max_length=50, unique=True, db_index=True)
    config = models.JSONField(
        default=dict,
        blank=True,
        help_text="Configuration: price columns, mapping rules",
    )
    credential_value = models.TextField(
        blank=True,
        default="",
        help_text="Session cookie, API key, or other credential",
    )
    credential_expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="When the credential expires",
    )
    credential_type = models.CharField(
        max_length=20,
        blank=True,
        default="",
        choices=[
            ("", "None"),
            ("cookie", "Session Cookie"),
            ("api_key", "API Key"),
            ("password", "Password"),
        ],
    )

    class Meta:
        db_table = "harvester_dealer"

    def __str__(self):
        return self.name
