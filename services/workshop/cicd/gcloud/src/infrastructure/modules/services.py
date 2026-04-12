"""Services module (Artifact Registry, Cloud Run services, IAM bindings)."""

import os

import pulumi
from pulumi_gcp import artifactregistry, cloudrun

from ..config import Config


class ServicesResources:
    """Cloud Run services and related resources."""

    def __init__(
        self,
        config: Config,
        api_sa_email: pulumi.Output[str],
        frontend_sa_email: pulumi.Output[str],
        secret_ids: dict[str, pulumi.Output[str]],
        vpc_connector_id: pulumi.Input[str] | None = None,
        create_api: bool = True,
        create_frontend: bool = True,
    ):
        """Create Cloud Run services and related resources.

        Args:
            config: Configuration object
            api_sa_email: API service account email
            frontend_sa_email: Frontend service account email
            secret_ids: Dictionary of secret IDs
            create_api: Whether to create API service
            create_frontend: Whether to create Frontend service
        """
        # Artifact Registry Repository
        self.artifact_registry_repo = artifactregistry.Repository(
            "artifact-registry-repo",
            project=config.project_id,
            location=config.region,
            repository_id=config.artifact_registry_repo,
            description="Docker repository for contextunity.router",
            format="DOCKER",
        )

        vpc_connector_ref: pulumi.Input[str] = (
            vpc_connector_id
            if vpc_connector_id is not None
            else f"projects/{config.project_id}/locations/{config.region}/connectors/{config.vpc_connector_name}"
        )

        # API Service (conditional)
        self.api_service = None
        if create_api:
            self.api_service = cloudrun.Service(
                "api-service",
                name=config.api_service_name,
                location=config.region,
                project=config.project_id,
                template=cloudrun.ServiceTemplateArgs(
                    spec=cloudrun.ServiceTemplateSpecArgs(
                        containers=[
                            cloudrun.ServiceTemplateSpecContainerArgs(
                                image=pulumi.Output.all(
                                    config.region,
                                    config.project_id,
                                    config.artifact_registry_repo,
                                    config.api_service_name,
                                    config.tag,
                                ).apply(
                                    lambda args: (
                                        f"{args[0]}-docker.pkg.dev/{args[1]}/{args[2]}/{args[3]}:{args[4]}"
                                    )
                                ),
                                ports=[
                                    cloudrun.ServiceTemplateSpecContainerPortArgs(
                                        container_port=8000
                                    )
                                ],
                                resources=cloudrun.ServiceTemplateSpecContainerResourcesArgs(
                                    limits={
                                        "cpu": "2",
                                        "memory": "2Gi",
                                    }
                                ),
                                envs=self._get_api_env_vars(config, secret_ids),
                            )
                        ],
                        service_account_name=api_sa_email,
                        timeout_seconds=300,
                    ),
                    metadata=cloudrun.ServiceTemplateMetadataArgs(
                        annotations={
                            "run.googleapis.com/ingress": "all",
                            "run.googleapis.com/launch-stage": "BETA",
                            # Wire VPC Access connector (created in modules/network.py).
                            # Use canonical connector reference to avoid perpetual diffs (Cloud Run may normalize to project number).
                            "run.googleapis.com/vpc-access-connector": vpc_connector_ref,
                            "run.googleapis.com/vpc-access-egress": "private-ranges-only",
                            "autoscaling.knative.dev/minScale": "1",  # Keep at least 1 instance for Telegram polling
                            "autoscaling.knative.dev/maxScale": "10",
                        }
                    ),
                ),
                traffics=[
                    cloudrun.ServiceTrafficArgs(
                        percent=100,
                        latest_revision=True,
                    )
                ],
                opts=pulumi.ResourceOptions(
                    ignore_changes=[
                        "metadata",  # Cloud Run adds read-only metadata (effectiveAnnotations, generation, etc.)
                        # NOTE: We do NOT ignore image - it must be updated when tag changes!
                        "template.spec.containers[0].liveness_probe",  # Health probes may be auto-configured
                        "template.spec.containers[0].startup_probe",  # Health probes may be auto-configured
                    ]
                ),
            )

        # Frontend Service (conditional)
        self.frontend_service = None
        if create_frontend:
            self.frontend_service = cloudrun.Service(
                "frontend-service",
                name=config.frontend_service_name,
                location=config.region,
                project=config.project_id,
                template=cloudrun.ServiceTemplateArgs(
                    spec=cloudrun.ServiceTemplateSpecContainerArgs(
                        containers=[
                            cloudrun.ServiceTemplateSpecContainerArgs(
                                image=pulumi.Output.all(
                                    config.region,
                                    config.project_id,
                                    config.artifact_registry_repo,
                                    config.frontend_service_name,
                                    config.tag,
                                ).apply(
                                    lambda args: (
                                        f"{args[0]}-docker.pkg.dev/{args[1]}/{args[2]}/{args[3]}:{args[4]}"
                                    )
                                ),
                                ports=[
                                    cloudrun.ServiceTemplateSpecContainerPortArgs(
                                        container_port=3000
                                    )
                                ],
                                resources=cloudrun.ServiceTemplateSpecContainerResourcesArgs(
                                    limits={
                                        "cpu": "1",
                                        "memory": "512Mi",
                                    }
                                ),
                                envs=self._get_frontend_env_vars(
                                    config,
                                    secret_ids,
                                    self.api_service.statuses[0].apply(lambda s: s.url)
                                    if self.api_service
                                    else pulumi.Output.from_input(""),
                                ),
                            )
                        ],
                        service_account_name=frontend_sa_email,
                        timeout_seconds=60,
                    ),
                    metadata=cloudrun.ServiceTemplateMetadataArgs(
                        annotations={
                            "run.googleapis.com/ingress": "all",
                            "run.googleapis.com/launch-stage": "BETA",
                            # Use canonical connector reference to avoid perpetual diffs (Cloud Run may normalize to project number).
                            "run.googleapis.com/vpc-access-connector": vpc_connector_ref,
                            "run.googleapis.com/vpc-access-egress": "private-ranges-only",
                            "autoscaling.knative.dev/minScale": "0",
                            "autoscaling.knative.dev/maxScale": "5",
                        }
                    ),
                ),
                traffics=[
                    cloudrun.ServiceTrafficArgs(
                        percent=100,
                        latest_revision=True,
                    )
                ],
                opts=pulumi.ResourceOptions(
                    ignore_changes=[
                        "metadata",  # Cloud Run adds read-only metadata (effectiveAnnotations, generation, etc.)
                        # NOTE: We do NOT ignore image - it must be updated when tag changes!
                    ]
                ),
            )

        # IAM bindings (conditional)
        self.api_invoker_binding = None
        self.frontend_public_binding = None

        if create_api and create_frontend:
            # Frontend service account can invoke API
            self.api_invoker_binding = cloudrun.IamMember(
                "api-invoker-frontend",
                project=self.api_service.project,
                location=self.api_service.location,
                service=self.api_service.name,
                role="roles/run.invoker",
                member=frontend_sa_email.apply(lambda email: f"serviceAccount:{email}"),
            )

        if create_frontend:
            # Frontend is publicly accessible
            self.frontend_public_binding = cloudrun.IamMember(
                "frontend-public-allusers",
                project=self.frontend_service.project,
                location=self.frontend_service.location,
                service=self.frontend_service.name,
                role="roles/run.invoker",
                member="allUsers",
            )

        # API is private (no public access binding)

    def _get_api_env_vars(
        self, config: Config, secret_ids: dict[str, pulumi.Output[str]]
    ) -> list[cloudrun.ServiceTemplateSpecContainerEnvArgs]:
        """Get environment variables for API service."""
        env_vars = [
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="PROJECT_ID", value=config.project_id
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="CU_ROUTER_VERTEX_PROJECT_ID", value=config.project_id
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="RAG_DB_NAME", value=config.rag_db_name
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DATA_STORE_ID_BLUE", value=config.data_store_id_blue or ""
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DATA_STORE_ID_GREEN", value=config.data_store_id_green or ""
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="CU_ROUTER_VERTEX_LOCATION", value=config.region
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="RAG_GCS_BUCKET", value=config.rag_gcs_bucket
            ),
            # Note: GEMINI_MODEL not set here - code uses its own default (gemini-2.5-flash)
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="GOOGLE_GENAI_USE_VERTEXAI", value="true"
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DB_TYPE", value="firestore"
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="FIRESTORE_DATABASE", value=config.firestore_database_name
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="ENVIRONMENT", value=config.environment_name
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="LANGFUSE_HOST", value=config.langfuse_host
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="SERVICE_NAME", value=config.api_service_name
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="TELEGRAM_POLLING_ENABLED", value=config.telegram_polling_enabled
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="BRAIN_ENGINE", value="cortex"
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DEBUG_PIPELINE", value=config.debug_pipeline
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DEBUG_WEB_SEARCH", value=config.debug_web_search
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="GOOGLE_CSE_ENABLED", value=config.google_cse_enabled
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="ALLOWED_ORIGINS", value=config.allowed_origins
            ),
        ]

        # Add Google CSE CX if provided
        if config.google_cse_cx:
            env_vars.append(
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="GOOGLE_CSE_CX", value=config.google_cse_cx
                )
            )

        # Add secrets
        env_vars.extend(
            [
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="LANGFUSE_PUBLIC_KEY",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["langfuse_public_key"],
                            key="latest",
                        )
                    ),
                ),
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="LANGFUSE_SECRET_KEY",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["langfuse_secret_key"],
                            key="latest",
                        )
                    ),
                ),
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="TELEGRAM_BOT_TOKEN",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["telegram_bot_token"],
                            key="latest",
                        )
                    ),
                ),
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="GOOGLE_CSE_API_KEY",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["google_cse_api_key"],
                            key="latest",
                        )
                    ),
                ),
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="SESSION_SECRET_KEY",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["session_secret_key"],
                            key="latest",
                        )
                    ),
                ),
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="SENTRY_DSN",
                    value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                        secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                            name=secret_ids["sentry_dsn"],
                            key="latest",
                        )
                    ),
                ),
            ]
        )

        return env_vars

    def _get_frontend_env_vars(
        self,
        config: Config,
        secret_ids: dict[str, pulumi.Output[str]],
        api_service_url: pulumi.Output[str],
    ) -> list[cloudrun.ServiceTemplateSpecContainerEnvArgs]:
        """Get environment variables for Frontend service."""
        env_vars = [
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_PUBLIC_API_URL", value="/api"
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_API_PROXY_TARGET",
                value=api_service_url,
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_PUBLIC_SENTRY_ENVIRONMENT",
                value=config.environment_name,
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_PUBLIC_SENTRY_DSN",
                value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                    secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                        name=secret_ids["sentry_dsn"],
                        key="latest",
                    )
                ),
            ),
        ]

        # Add BUILD_NUMBER if provided (set during deployment via Pulumi config)
        # Check Pulumi config first, then environment variable
        pulumi_config = pulumi.Config("contextunity.router-gcloud")
        build_number = pulumi_config.get("build_number") or os.getenv("BUILD_NUMBER")
        if build_number:
            env_vars.append(
                cloudrun.ServiceTemplateSpecContainerEnvArgs(
                    name="NUXT_PUBLIC_BUILD_NUMBER", value=build_number
                )
            )

        return env_vars
