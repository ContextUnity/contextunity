"""Secrets module (Secret Manager)."""

import pulumi
from pulumi_gcp import secretmanager

from ..config import Config


class SecretsResources:
    """Secret Manager resources."""

    def __init__(
        self,
        config: Config,
        *,
        api_sa_email: pulumi.Output[str],
        frontend_sa_email: pulumi.Output[str],
    ):
        self.database_dsn = secretmanager.Secret(
            "database-dsn",
            project=config.project_id,
            secret_id="DATABASE_DSN",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.api_secret_key = secretmanager.Secret(
            "api-secret-key",
            project=config.project_id,
            secret_id="API_SECRET_KEY",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        api_secrets = [self.database_dsn, self.api_secret_key]
        for i, s in enumerate(api_secrets):
            secretmanager.SecretIamMember(
                f"api-secret-accessor-{i}",
                project=config.project_id,
                secret_id=s.secret_id,
                role="roles/secretmanager.secretAccessor",
                member=api_sa_email.apply(lambda email: f"serviceAccount:{email}"),
            )

    def get_secret_ids(self) -> dict[str, str]:
        return {
            "database_dsn": self.database_dsn.secret_id,
            "api_secret_key": self.api_secret_key.secret_id,
        }
