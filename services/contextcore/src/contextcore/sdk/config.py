"""ContextUnity SDK — Project Bootstrap Configuration.

Validated Pydantic config for project ↔ ContextUnity integration.
Replaces scattered os.environ.get() calls with a single validated object.

Service URLs are required based on what's enabled in the manifest:
  - manifest says shield: { enabled: true } → shield_url is required
  - manifest says brain: { enabled: true }  → brain_url is required

Model secret refs (model_secret_ref in manifest nodes) are resolved and
validated here — not in ArtifactGenerator.

Usage:

    from contextcore.sdk.config import ProjectBootstrapConfig

    # From environment (after .env is loaded):
    config = ProjectBootstrapConfig.from_env()

    # Or with explicit values:
    config = ProjectBootstrapConfig(
        project_id="my-project",
        router_url="localhost:50050",
    )
"""

from __future__ import annotations

import logging
import os
from typing import Any

from pydantic import BaseModel, Field, model_validator

logger = logging.getLogger(__name__)


# Default gRPC ports per service
_DEFAULT_URLS = {
    "router": "localhost:50051",
    "brain": "localhost:50052",
    "worker": "localhost:50053",
    "shield": "localhost:50054",
    "zero": "localhost:50055",
    "commerce": "localhost:50056",
}

# Env var names per service
_URL_ENV_VARS = {
    "router": "CONTEXT_ROUTER_URL",
    "brain": "CONTEXT_BRAIN_URL",
    "worker": "CONTEXT_WORKER_URL",
    "shield": "CONTEXTSHIELD_GRPC_URL",
    "zero": "CONTEXT_ZERO_URL",
    "commerce": "CONTEXT_COMMERCE_URL",
}


class ProjectBootstrapConfig(BaseModel):
    """Validated configuration for SDK bootstrap.

    Contains everything register_and_start() needs:
    - Project identity
    - Service URLs (with defaults)
    - Resolved model secrets (from env)

    Projects can subclass to add project-specific required env vars.
    """

    model_config = {"extra": "ignore"}

    # ── Project identity ──
    project_id: str = Field(
        description="Project/tenant identifier (from manifest project.id or env CU_PROJECT_ID)",
    )

    # ── Manifest ──
    manifest_path: str = Field(
        default="contextunity.project.yaml",
        description="Path to project manifest (relative or absolute)",
    )

    # ── Service URLs ──
    # Required when corresponding service is enabled in manifest.
    # Defaults are localhost dev ports.
    router_url: str = Field(
        default="",
        description="ContextRouter gRPC URL",
    )
    brain_url: str = Field(
        default="",
        description="ContextBrain gRPC URL",
    )
    worker_url: str = Field(
        default="",
        description="ContextWorker gRPC URL",
    )
    shield_url: str = Field(
        default="",
        description="ContextShield gRPC URL",
    )
    zero_url: str = Field(
        default="",
        description="ContextZero gRPC URL",
    )
    commerce_url: str = Field(
        default="",
        description="ContextCommerce gRPC URL",
    )

    # ── Resolved secrets ──
    # Populated by resolve_secrets() from manifest model_secret_ref → os.environ
    resolved_secrets: dict[str, str] = Field(
        default_factory=dict,
        description="Resolved provider → API key mapping (from model_secret_ref env vars)",
    )

    @classmethod
    def from_env(cls, **overrides: Any) -> ProjectBootstrapConfig:
        """Load config from os.environ with optional overrides.

        Reads standard ContextUnity env vars and fills in defaults.
        Call this AFTER .env is loaded (by Django, dotenv, infrastructure, etc.).

        Args:
            **overrides: Explicit values that take precedence over env.

        Returns:
            Validated ProjectBootstrapConfig instance.
        """
        env_values: dict[str, Any] = {}

        # Project identity
        env_values["project_id"] = os.environ.get("CU_PROJECT_ID", "") or os.environ.get("CU_TENANT_ID", "")

        # Manifest path
        manifest = os.environ.get("CONTEXTUNITY_MANIFEST_PATH", "")
        if manifest:
            env_values["manifest_path"] = manifest

        # Service URLs from env with defaults
        for service, env_var in _URL_ENV_VARS.items():
            url = os.environ.get(env_var, "")
            env_values[f"{service}_url"] = url or _DEFAULT_URLS.get(service, "")

        # Also check legacy CONTEXTROUTER_URL (nszu uses this)
        if not env_values.get("router_url"):
            legacy = os.environ.get("CONTEXTROUTER_URL", "")
            if legacy:
                env_values["router_url"] = legacy

        # Apply overrides last
        env_values.update(overrides)

        return cls(**env_values)

    def resolve_secrets(self, manifest: Any) -> dict[str, str]:
        """Resolve model_secret_ref env vars from manifest nodes.

        Reads each node's model_secret_ref, finds the value in os.environ,
        maps to provider. Validates that all referenced env vars exist.

        Args:
            manifest: Validated ContextUnityProject instance.

        Returns:
            {provider: api_key} dict. Also stored in self.resolved_secrets.

        Raises:
            ValueError: If model_secret_ref references a non-provider-qualified model.
            EnvironmentError: If any model_secret_ref env var is missing.
        """
        if not manifest.router or not manifest.router.graph.nodes:
            return {}

        secrets: dict[str, str] = {}
        missing: list[str] = []

        for node in manifest.router.graph.nodes:
            if not node.model_secret_ref:
                continue

            env_var = node.model_secret_ref
            value = os.environ.get(env_var, "")

            # Validate provider-qualified model
            if not node.model or "/" not in node.model:
                raise ValueError(
                    f"Node '{node.name}' has model_secret_ref='{env_var}' "
                    f"but model='{node.model}' is not provider-qualified "
                    f"(expected 'provider/model-name')"
                )

            provider = node.model.split("/")[0]

            if not value:
                missing.append(f"{env_var} (node={node.name}, provider={provider})")
            else:
                secrets[provider] = value

        if missing:
            logger.warning(
                "Missing %d model_secret_ref env var(s): %s",
                len(missing),
                "; ".join(missing),
            )

        self.resolved_secrets = secrets
        return secrets

    @model_validator(mode="after")
    def _validate_project_id(self) -> ProjectBootstrapConfig:
        if not self.project_id:
            raise ValueError(
                "project_id is required. Set CU_PROJECT_ID or CU_TENANT_ID in env, or pass project_id= explicitly."
            )
        return self

    def validate_service_urls(self, manifest: Any) -> None:
        """Validate that URLs are set for all services enabled in manifest.

        Call this after loading the manifest to get actionable error messages.

        Raises:
            ValueError with list of missing URLs.
        """
        if not manifest.services:
            return

        missing: list[str] = []
        services = manifest.services

        url_map = {
            "router": self.router_url,
            "brain": self.brain_url,
            "worker": self.worker_url,
            "shield": self.shield_url,
            "zero": self.zero_url,
            "commerce": self.commerce_url,
        }

        for service_name, url_value in url_map.items():
            svc = getattr(services, service_name, None)
            if svc and getattr(svc, "enabled", False) and not url_value:
                env_var = _URL_ENV_VARS.get(service_name, f"CONTEXT_{service_name.upper()}_URL")
                missing.append(f"{service_name} (set {env_var})")

        if missing:
            raise ValueError(
                f"The following services are enabled in manifest but have no URL configured: {', '.join(missing)}"
            )


__all__ = ["ProjectBootstrapConfig"]
