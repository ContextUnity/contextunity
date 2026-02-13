"""Storage module (GCS buckets and Firestore)."""

import pulumi
from pulumi_gcp import firestore, storage

from ..config import Config


class StorageResources:
    """Storage resources (GCS buckets and Firestore)."""

    def __init__(self, config: Config):
        """Create storage resources."""
        # RAG Data Bucket
        self.rag_bucket = storage.Bucket(
            "rag-bucket",
            name=config.rag_gcs_bucket,
            project=config.project_id,
            location="US",
            force_destroy=False,
            uniform_bucket_level_access=True,
        )

        # Cloud Build Bucket
        self.cloudbuild_bucket = storage.Bucket(
            "cloudbuild-bucket",
            name=f"{config.project_id}_cloudbuild",
            project=config.project_id,
            location="US",
            force_destroy=False,
            uniform_bucket_level_access=False,
        )

        # Cloud Run Sources Bucket
        self.run_sources_bucket = storage.Bucket(
            "run-sources-bucket",
            name=f"run-sources-{config.project_id}-{config.region}",
            project=config.project_id,
            location=config.region.upper().replace("-", "_"),
            force_destroy=False,
            uniform_bucket_level_access=True,
            cors=[
                storage.BucketCorArgs(
                    max_age_seconds=0,
                    methods=["GET"],
                    origins=[
                        "https://*.cloud.google.com",
                        "https://*.corp.google.com",
                        "https://*.corp.google.com:*",
                        "https://*.cloud.google",
                        "https://*.byoid.goog",
                    ],
                    response_headers=[],
                )
            ],
        )

        # Firestore Database
        self.firestore_database = firestore.Database(
            "firestore-database",
            project=config.project_id,
            name=config.firestore_database_name,
            location_id="us-central1",
            type="FIRESTORE_NATIVE",
        )

        # Firestore TTL policy for telegram link codes (optional)
        # Collection group: telegram_link_codes
        # Field: expires_at (timestamp)
        #
        # NOTE: Firestore TTL deletions are asynchronous (can lag), so the API
        # still enforces expiry at claim time.
        # NOTE: The 'state' field in ttl_config is read-only and set automatically by GCP.
        # We only need to provide ttl_config to enable TTL - the state will be set automatically.
        self.telegram_link_codes_ttl_field = firestore.Field(
            "telegram-link-codes-expires-at-ttl",
            project=config.project_id,
            database=config.firestore_database_name,
            collection="telegram_link_codes",
            field="expires_at",
            ttl_config=firestore.FieldTtlConfigArgs(),  # Just providing ttl_config enables TTL
            opts=pulumi.ResourceOptions(depends_on=[self.firestore_database]),
        )






