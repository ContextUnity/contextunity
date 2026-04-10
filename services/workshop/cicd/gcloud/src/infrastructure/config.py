"""Configuration management for Pulumi infrastructure."""

import os

import pulumi


class Config:
    """Loads and validates configuration from Pulumi stack config and environment variables."""

    def __init__(self):
        """Initialize configuration from Pulumi config and environment variables."""
        config = pulumi.Config()

        # Required variables
        self.project_id = config.get("project_id") or os.getenv("PROJECT_ID")
        if not self.project_id:
            raise ValueError(
                "project_id must be set in Pulumi config or PROJECT_ID env var"
            )

        self.region = config.get("region") or os.getenv("REGION", "us-central1")

        # Blue-Green Data Store configuration
        # rag_db_name can be "blue", "green" (symbolic), or an actual datastore ID
        self.rag_db_name = config.get("rag_db_name") or os.getenv("RAG_DB_NAME")
        self.data_store_id_blue = config.get("data_store_id_blue") or os.getenv(
            "DATA_STORE_ID_BLUE"
        )
        self.data_store_id_green = config.get("data_store_id_green") or os.getenv(
            "DATA_STORE_ID_GREEN"
        )

        if not self.rag_db_name:
            raise ValueError(
                "rag_db_name must be set in Pulumi config or RAG_DB_NAME env var"
            )

        # Validate: if using symbolic name, the corresponding actual ID must be set
        if self.rag_db_name.lower() == "blue" and not self.data_store_id_blue:
            raise ValueError("rag_db_name=blue but data_store_id_blue is not set")
        if self.rag_db_name.lower() == "green" and not self.data_store_id_green:
            raise ValueError("rag_db_name=green but data_store_id_green is not set")

        # Optional variables with defaults
        self.firestore_database_name = config.get(
            "firestore_database_name"
        ) or os.getenv("FIRESTORE_DATABASE_NAME", self.project_id)
        self.rag_gcs_bucket = config.get("rag_gcs_bucket") or os.getenv(
            "RAG_GCS_BUCKET", f"{self.project_id}-rag-data"
        )
        # Note: GEMINI_MODEL is not set at deploy time - the code uses its own default
        self.artifact_registry_repo = config.get("artifact_registry_repo") or os.getenv(
            "ARTIFACT_REGISTRY_REPO", "contextunity.router-repo"
        )

        # VPC configuration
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

        # Deployment configuration
        self.deployment_target = config.get("deployment_target") or os.getenv(
            "TARGET", "all"
        )
        self.skip_build = config.get_bool("skip_build") or (
            os.getenv("SKIP_BUILD", "false").lower() == "true"
        )
        self.tag = config.get("tag") or os.getenv("TAG")
        if not self.tag:
            # Try to get git commit hash
            import subprocess

            try:
                self.tag = (
                    subprocess.check_output(["git", "rev-parse", "--short", "HEAD"])
                    .decode()
                    .strip()
                )
            except Exception:
                self.tag = "latest"

        # Service names (configurable)
        self.api_service_name = config.get("api_service_name") or os.getenv(
            "API_SERVICE_NAME", "contextunity.router-api"
        )
        self.frontend_service_name = config.get("frontend_service_name") or os.getenv(
            "FRONTEND_SERVICE_NAME", "contextunity.router-frontend"
        )
        self.api_sa_id = config.get("api_sa_id") or os.getenv(
            "API_SA_ID", "contextunity.router-api-sa"
        )
        self.frontend_sa_id = config.get("frontend_sa_id") or os.getenv(
            "FRONTEND_SA_ID", "contextunity.router-front-sa"
        )

        # Environment variables for Cloud Run services
        self.environment_name = config.get("environment_name") or os.getenv(
            "ENVIRONMENT", "production"
        )
        self.langfuse_host = config.get("langfuse_host") or os.getenv(
            "LANGFUSE_HOST", "https://us.cloud.langfuse.com"
        )
        self.debug_pipeline = config.get("debug_pipeline") or os.getenv(
            "DEBUG_PIPELINE", "0"
        )
        self.debug_web_search = config.get("debug_web_search") or os.getenv(
            "DEBUG_WEB_SEARCH", "0"
        )
        self.google_cse_enabled = config.get("google_cse_enabled") or os.getenv(
            "GOOGLE_CSE_ENABLED", "0"
        )
        self.google_cse_cx = config.get("google_cse_cx") or os.getenv(
            "GOOGLE_CSE_CX", ""
        )
        self.allowed_origins = config.get("allowed_origins") or os.getenv(
            "ALLOWED_ORIGINS", "https://example.com"
        )

        # Telegram polling must be enabled for Cloud Run
        self.telegram_polling_enabled = "1"

    def get_image_tag(self) -> str:
        """Get the Docker image tag to use."""
        return self.tag

    def get_api_image(self) -> str:
        """Get the full API Docker image URL."""
        return (
            f"{self.region}-docker.pkg.dev/{self.project_id}/{self.artifact_registry_repo}/"
            f"{self.api_service_name}:{self.tag}"
        )

    def get_frontend_image(self) -> str:
        """Get the full Frontend Docker image URL."""
        return (
            f"{self.region}-docker.pkg.dev/{self.project_id}/{self.artifact_registry_repo}/"
            f"{self.frontend_service_name}:{self.tag}"
        )
