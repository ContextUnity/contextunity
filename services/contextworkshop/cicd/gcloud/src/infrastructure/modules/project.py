"""GCP project API enablement module."""

from pulumi_gcp import projects

from ..config import Config


def create_project_services(config: Config) -> dict[str, projects.Service]:
    """Enable required GCP APIs for the project."""
    required_services = [
        "run.googleapis.com",
        "artifactregistry.googleapis.com",
        "cloudbuild.googleapis.com",
        "secretmanager.googleapis.com",
        "aiplatform.googleapis.com",
        "discoveryengine.googleapis.com",
        "firestore.googleapis.com",
        "compute.googleapis.com",
        "vpcaccess.googleapis.com",
        "iamcredentials.googleapis.com",
        "storage-component.googleapis.com",
        "storage-api.googleapis.com",
    ]

    services = {}
    for service_name in required_services:
        services[service_name] = projects.Service(
            f"service-{service_name.replace('.', '-')}",
            project=config.project_id,
            service=service_name,
            disable_on_destroy=False,
        )

    return services






