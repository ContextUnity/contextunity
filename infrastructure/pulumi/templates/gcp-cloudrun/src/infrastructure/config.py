"""Configuration management for Pulumi infrastructure."""

import os

import pulumi


class Config:
    """Loads and validates configuration from Pulumi stack config and environment variables."""

    def __init__(self):
        config = pulumi.Config()

        self.project_id = config.get("project_id") or os.getenv("PROJECT_ID")
        if not self.project_id:
            raise ValueError(
                "project_id must be set in Pulumi config or PROJECT_ID env var"
            )

        self.region = config.get("region") or os.getenv("REGION", "us-central1")

        self.data_gcs_bucket = config.get("data_gcs_bucket") or os.getenv(
            "DATA_GCS_BUCKET", f"{self.project_id}-data"
        )
        self.artifact_registry_repo = config.get("artifact_registry_repo") or os.getenv(
            "ARTIFACT_REGISTRY_REPO", "my-service-repo"
        )

        self.vpc_name = config.get("vpc_name") or os.getenv(
            "VPC_NAME", f"{self.project_id}-vpc"
        )
        self.vpc_subnet_name = config.get("vpc_subnet_name") or os.getenv(
            "VPC_SUBNET_NAME", f"{self.project_id}-subnet"
        )
        self.vpc_subnet_cidr = config.get("vpc_subnet_cidr") or os.getenv(
            "VPC_SUBNET_CIDR", "10.0.0.0/20"
        )
        self.vpc_connector_name = config.get("vpc_connector_name") or os.getenv(
            "VPC_CONNECTOR_NAME", f"{self.project_id}-connector"
        )
        self.vpc_connector_cidr = config.get("vpc_connector_cidr") or os.getenv(
            "VPC_CONNECTOR_CIDR", "10.8.1.0/28"
        )
        self.vpc_connector_min_instances = config.get_int(
            "vpc_connector_min_instances"
        ) or int(os.getenv("VPC_CONNECTOR_MIN_INSTANCES", "2"))
        self.vpc_connector_max_instances = config.get_int(
            "vpc_connector_max_instances"
        ) or int(os.getenv("VPC_CONNECTOR_MAX_INSTANCES", "10"))
        self.vpc_connector_machine_type = config.get(
            "vpc_connector_machine_type"
        ) or os.getenv("VPC_CONNECTOR_MACHINE_TYPE", "e2-micro")

        self.deployment_target = config.get("deployment_target") or os.getenv(
            "TARGET", "all"
        )
        self.skip_build = config.get_bool("skip_build") or (
            os.getenv("SKIP_BUILD", "false").lower() == "true"
        )
        self.tag = config.get("tag") or os.getenv("TAG")
        if not self.tag:
            try:
                import subprocess

                self.tag = (
                    subprocess.check_output(["git", "rev-parse", "--short", "HEAD"])
                    .decode()
                    .strip()
                )
            except Exception:
                self.tag = "latest"

        self.api_service_name = config.get("api_service_name") or os.getenv(
            "API_SERVICE_NAME", "my-service-api"
        )
        self.frontend_service_name = config.get("frontend_service_name") or os.getenv(
            "FRONTEND_SERVICE_NAME", "my-service-frontend"
        )
        self.api_sa_id = config.get("api_sa_id") or os.getenv("API_SA_ID", "api-sa")
        self.frontend_sa_id = config.get("frontend_sa_id") or os.getenv(
            "FRONTEND_SA_ID", "frontend-sa"
        )

        self.environment_name = config.get("environment_name") or os.getenv(
            "ENVIRONMENT", "production"
        )

    def get_image_tag(self) -> str:
        return self.tag

    def get_api_image(self) -> str:
        return f"{self.region}-docker.pkg.dev/{self.project_id}/{self.artifact_registry_repo}/{self.api_service_name}:{self.tag}"

    def get_frontend_image(self) -> str:
        return f"{self.region}-docker.pkg.dev/{self.project_id}/{self.artifact_registry_repo}/{self.frontend_service_name}:{self.tag}"
