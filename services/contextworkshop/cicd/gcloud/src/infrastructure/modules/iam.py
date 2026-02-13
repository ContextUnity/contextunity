"""IAM module (service accounts and bindings)."""

from pulumi_gcp import projects, serviceaccount

from ..config import Config


class IAMResources:
    """IAM resources (service accounts and bindings)."""

    def __init__(self, config: Config):
        """Create IAM resources."""
        # Service Accounts
        self.api_sa = serviceaccount.Account(
            "api-sa",
            project=config.project_id,
            account_id=config.api_sa_id,
            display_name=f"{config.api_service_name} Service Account",
        )

        self.frontend_sa = serviceaccount.Account(
            "frontend-sa",
            project=config.project_id,
            account_id=config.frontend_sa_id,
            display_name=f"{config.frontend_service_name} Service Account",
        )

        # Project-level IAM bindings for API service account
        projects.IAMMember(
            "api-aiplatform-user",
            project=config.project_id,
            role="roles/aiplatform.user",
            member=self.api_sa.email.apply(lambda email: f"serviceAccount:{email}"),
        )

        projects.IAMMember(
            "api-discoveryengine-viewer",
            project=config.project_id,
            role="roles/discoveryengine.viewer",
            member=self.api_sa.email.apply(lambda email: f"serviceAccount:{email}"),
        )

        projects.IAMMember(
            "api-storage-object-viewer",
            project=config.project_id,
            role="roles/storage.objectViewer",
            member=self.api_sa.email.apply(lambda email: f"serviceAccount:{email}"),
        )

        projects.IAMMember(
            "api-datastore-user",
            project=config.project_id,
            role="roles/datastore.user",
            member=self.api_sa.email.apply(lambda email: f"serviceAccount:{email}"),
        )
        # Note: Secret Manager access is granted at secret-level in modules/secrets.py






