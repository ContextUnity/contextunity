"""Main Pulumi program entry point."""

import pulumi

from .config import Config
from .modules import iam, network, project, secrets, services, storage


def main():
    """Main Pulumi program."""
    config = Config()
    
    # Note: Docker images should be built BEFORE running pulumi up
    # Use the deploy.sh script which handles build -> push -> deploy workflow
    # If skip_build is false, the deploy script will build images first

    # Enable GCP APIs
    project_services = project.create_project_services(config)

    # Create network resources
    network_resources = network.NetworkResources(config)

    # Create IAM resources
    iam_resources = iam.IAMResources(config)

    # Create storage resources
    storage_resources = storage.StorageResources(config)

    # Create secrets + grant least-privilege access to service accounts
    secrets_resources = secrets.SecretsResources(
        config,
        api_sa_email=iam_resources.api_sa.email,
        frontend_sa_email=iam_resources.frontend_sa.email,
    )
    secret_ids = secrets_resources.get_secret_ids()

    # Create services (Artifact Registry, Cloud Run)
    # Conditionally create services based on target
    target = config.deployment_target
    create_api = target in ["api", "all"]
    create_frontend = target in ["frontend", "all"]
    
    # Frontend always needs API service reference, so create API if frontend is requested
    if create_frontend and not create_api:
        create_api = True  # Frontend needs API URL reference
    
    services_resources = services.ServicesResources(
        config=config,
        api_sa_email=iam_resources.api_sa.email,
        frontend_sa_email=iam_resources.frontend_sa.email,
        secret_ids=secret_ids,
        vpc_connector_id=network_resources.connector.id,
        create_api=create_api,
        create_frontend=create_frontend,
    )

    # Export outputs
    pulumi.export("project_id", config.project_id)
    pulumi.export("region", config.region)

    if services_resources.api_service:
        pulumi.export("api_url", services_resources.api_service.statuses[0].apply(lambda s: s.url))
    if services_resources.frontend_service:
        pulumi.export(
            "frontend_url",
            services_resources.frontend_service.statuses[0].apply(lambda s: s.url),
        )

    pulumi.export("artifact_registry_repo", config.artifact_registry_repo)
    pulumi.export("api_service_account", iam_resources.api_sa.email)
    pulumi.export("frontend_service_account", iam_resources.frontend_sa.email)


if __name__ == "__main__":
    main()






