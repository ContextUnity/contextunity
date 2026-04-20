"""Storage module (GCS buckets)."""

from pulumi_gcp import storage

from ..config import Config


class StorageResources:
    """Storage resources (GCS buckets for assets and build artifacts)."""

    def __init__(self, config: Config):
        self.data_bucket = storage.Bucket(
            "data-bucket",
            name=config.data_gcs_bucket,
            project=config.project_id,
            location="US",
            force_destroy=False,
            uniform_bucket_level_access=True,
        )

        self.cloudbuild_bucket = storage.Bucket(
            "cloudbuild-bucket",
            name=f"{config.project_id}_cloudbuild",
            project=config.project_id,
            location="US",
            force_destroy=False,
            uniform_bucket_level_access=False,
        )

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
                    origins=["https://*.cloud.google.com"],
                    response_headers=[],
                )
            ],
        )
