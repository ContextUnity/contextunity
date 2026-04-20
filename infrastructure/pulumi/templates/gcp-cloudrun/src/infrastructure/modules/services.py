"""Services module (Artifact Registry, Cloud Run services, IAM bindings)."""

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
        self.artifact_registry_repo = artifactregistry.Repository(
            "artifact-registry-repo",
            project=config.project_id,
            location=config.region,
            repository_id=config.artifact_registry_repo,
            description="Docker repository for services",
            format="DOCKER",
        )

        vpc_connector_ref: pulumi.Input[str] = (
            vpc_connector_id
            if vpc_connector_id is not None
            else f"projects/{config.project_id}/locations/{config.region}/connectors/{config.vpc_connector_name}"
        )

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
                                    limits={"cpu": "2", "memory": "2Gi"}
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
                            "run.googleapis.com/vpc-access-connector": vpc_connector_ref,
                            "run.googleapis.com/vpc-access-egress": "private-ranges-only",
                            "autoscaling.knative.dev/minScale": "1",
                            "autoscaling.knative.dev/maxScale": "10",
                        }
                    ),
                ),
                traffics=[
                    cloudrun.ServiceTrafficArgs(percent=100, latest_revision=True)
                ],
                opts=pulumi.ResourceOptions(
                    ignore_changes=[
                        "metadata",
                        "template.spec.containers[0].liveness_probe",
                        "template.spec.containers[0].startup_probe",
                    ]
                ),
            )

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
                                    limits={"cpu": "1", "memory": "512Mi"}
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
                            "run.googleapis.com/vpc-access-connector": vpc_connector_ref,
                            "run.googleapis.com/vpc-access-egress": "private-ranges-only",
                            "autoscaling.knative.dev/minScale": "0",
                            "autoscaling.knative.dev/maxScale": "5",
                        }
                    ),
                ),
                traffics=[
                    cloudrun.ServiceTrafficArgs(percent=100, latest_revision=True)
                ],
                opts=pulumi.ResourceOptions(ignore_changes=["metadata"]),
            )

        if create_api and create_frontend:
            self.api_invoker_binding = cloudrun.IamMember(
                "api-invoker-frontend",
                project=self.api_service.project,
                location=self.api_service.location,
                service=self.api_service.name,
                role="roles/run.invoker",
                member=frontend_sa_email.apply(lambda email: f"serviceAccount:{email}"),
            )

        if create_frontend:
            self.frontend_public_binding = cloudrun.IamMember(
                "frontend-public-allusers",
                project=self.frontend_service.project,
                location=self.frontend_service.location,
                service=self.frontend_service.name,
                role="roles/run.invoker",
                member="allUsers",
            )

    def _get_api_env_vars(
        self, config: Config, secret_ids: dict[str, pulumi.Output[str]]
    ) -> list[cloudrun.ServiceTemplateSpecContainerEnvArgs]:
        return [
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="PROJECT_ID", value=config.project_id
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="ENVIRONMENT", value=config.environment_name
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="DATABASE_DSN",
                value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                    secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                        name=secret_ids["database_dsn"], key="latest"
                    )
                ),
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="API_SECRET_KEY",
                value_from=cloudrun.ServiceTemplateSpecContainerEnvValueFromArgs(
                    secret_key_ref=cloudrun.ServiceTemplateSpecContainerEnvValueFromSecretKeyRefArgs(
                        name=secret_ids["api_secret_key"], key="latest"
                    )
                ),
            ),
        ]

    def _get_frontend_env_vars(
        self,
        config: Config,
        secret_ids: dict[str, pulumi.Output[str]],
        api_service_url: pulumi.Output[str],
    ) -> list[cloudrun.ServiceTemplateSpecContainerEnvArgs]:
        return [
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_PUBLIC_API_URL", value="/api"
            ),
            cloudrun.ServiceTemplateSpecContainerEnvArgs(
                name="NUXT_API_PROXY_TARGET", value=api_service_url
            ),
        ]
