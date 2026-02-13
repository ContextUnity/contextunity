"""Secrets module (Secret Manager)."""

from pulumi_gcp import secretmanager
import pulumi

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
        """Create Secret Manager secrets and grant least-privilege access."""
        self.langfuse_public_key = secretmanager.Secret(
            "langfuse-public-key",
            project=config.project_id,
            secret_id="LANGFUSE_PUBLIC_KEY",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.langfuse_secret_key = secretmanager.Secret(
            "langfuse-secret-key",
            project=config.project_id,
            secret_id="LANGFUSE_SECRET_KEY",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.telegram_bot_token = secretmanager.Secret(
            "telegram-bot-token",
            project=config.project_id,
            secret_id="TELEGRAM_BOT_TOKEN",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.google_cse_api_key = secretmanager.Secret(
            "google-cse-api-key",
            project=config.project_id,
            secret_id="GOOGLE_CSE_API_KEY",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.session_secret_key = secretmanager.Secret(
            "session-secret-key",
            project=config.project_id,
            secret_id="SESSION_SECRET_KEY",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        self.sentry_dsn = secretmanager.Secret(
            "sentry-dsn",
            project=config.project_id,
            secret_id="SENTRY_DSN",
            replication=secretmanager.SecretReplicationArgs(
                auto=secretmanager.SecretReplicationAutoArgs()
            ),
        )

        # Secret-level IAM (least privilege)
        # API needs all runtime secrets.
        api_secrets = [
            self.langfuse_public_key,
            self.langfuse_secret_key,
            self.telegram_bot_token,
            self.google_cse_api_key,
            self.session_secret_key,
            self.sentry_dsn,
        ]
        for i, s in enumerate(api_secrets):
            secretmanager.SecretIamMember(
                f"api-secret-accessor-{i}",
                project=config.project_id,
                secret_id=s.secret_id,
                role="roles/secretmanager.secretAccessor",
                member=api_sa_email.apply(lambda email: f"serviceAccount:{email}"),
            )

        # Frontend should only access the secrets it consumes at runtime.
        frontend_secrets = [
            self.sentry_dsn,
        ]
        for i, s in enumerate(frontend_secrets):
            secretmanager.SecretIamMember(
                f"frontend-secret-accessor-{i}",
                project=config.project_id,
                secret_id=s.secret_id,
                role="roles/secretmanager.secretAccessor",
                member=frontend_sa_email.apply(lambda email: f"serviceAccount:{email}"),
            )

    def get_secret_ids(self) -> dict[str, str]:
        """Get dictionary of secret IDs."""
        return {
            "langfuse_public_key": self.langfuse_public_key.secret_id,
            "langfuse_secret_key": self.langfuse_secret_key.secret_id,
            "telegram_bot_token": self.telegram_bot_token.secret_id,
            "google_cse_api_key": self.google_cse_api_key.secret_id,
            "session_secret_key": self.session_secret_key.secret_id,
            "sentry_dsn": self.sentry_dsn.secret_id,
        }






