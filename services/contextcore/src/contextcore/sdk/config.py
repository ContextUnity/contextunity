"""ContextUnity SDK — Project Bootstrap Configuration.

Validated Pydantic config for project ↔ ContextUnity integration.
Single entry point for os.environ access — replaces scattered os.getenv() calls.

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

import os
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from contextcore.manifest.models import ContextUnityProject
    from contextcore.signing import AuthBackend

from pydantic import BaseModel, Field

from contextcore.logging import get_context_unit_logger

logger = get_context_unit_logger(__name__)


# Service → (canonical_env_var, default_url)
# Canonical: CONTEXTROUTER_GRPC_URL, CONTEXTBRAIN_GRPC_URL, etc. (uniform *_GRPC_URL suffix)
_SERVICE_ENV: dict[str, tuple[str, str]] = {
    "router": ("CONTEXTROUTER_GRPC_URL", "localhost:50051"),
    "brain": ("CONTEXTBRAIN_GRPC_URL", "localhost:50052"),
    "worker": ("CONTEXTWORKER_GRPC_URL", "localhost:50053"),
    "shield": ("CONTEXTSHIELD_GRPC_URL", "localhost:50054"),
    "zero": ("CONTEXTZERO_GRPC_URL", "localhost:50055"),
    "commerce": ("CONTEXTCOMMERCE_GRPC_URL", "localhost:50056"),
}


class ProjectBootstrapConfig(BaseModel):
    """Validated configuration for SDK bootstrap.

    Contains everything register_and_start() needs:
    - Project identity
    - Service URLs (with defaults)

    Projects can subclass to add project-specific required env vars.
    """

    model_config = {"extra": "ignore"}

    # ── Project identity ──
    project_id: str = Field(
        default="",
        description="Project identifier (populated automatically from manifest during bootstrap).",
    )

    # ── Manifest ──
    manifest_path: str = Field(
        default="contextunity.project.yaml",
        description="Path to project manifest (relative or absolute)",
    )

    # ── Service URLs ──
    # Required when corresponding service is enabled in manifest.
    # Defaults are localhost dev ports.
    router_url: str = Field(default="", description="ContextRouter gRPC URL")
    brain_url: str = Field(default="", description="ContextBrain gRPC URL")
    worker_url: str = Field(default="", description="ContextWorker gRPC URL")
    shield_url: str = Field(default="", description="ContextShield gRPC URL")
    zero_url: str = Field(default="", description="ContextZero gRPC URL")
    commerce_url: str = Field(default="", description="ContextCommerce gRPC URL")

    def get_auth_backend(self, shield_enabled: bool = True) -> AuthBackend:
        """Get the authentication backend based on config.

        Uses Shield if shield_url is set AND shield_enabled is True.
        Otherwise falls back to HMAC.
        project_id comes from manifest (via this config), CU_PROJECT_SECRET from env.
        """
        from contextcore.signing import get_signing_backend

        return get_signing_backend(
            project_id=self.project_id,
            shield_url=self.shield_url if shield_enabled else "",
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

        # Manifest path
        manifest = os.environ.get("CONTEXTUNITY_MANIFEST_PATH", "")
        if manifest:
            env_values["manifest_path"] = manifest

        # Service URLs: env var → default
        for service, (env_var, default) in _SERVICE_ENV.items():
            field = f"{service}_url"
            url = os.environ.get(env_var, "")
            env_values[field] = url or default

        # Apply overrides last (explicit > env > defaults)
        env_values.update(overrides)

        try:
            return cls(**env_values)
        except Exception as e:
            from contextcore.exceptions import ConfigurationError

            raise ConfigurationError(f"Bootstrap config invalid: {str(e)}") from e

    def resolve_secrets(self, manifest: "ContextUnityProject") -> dict[str, str]:
        """Resolve model_secret_ref env vars from manifest nodes.

        Reads each node's model_secret_ref, finds the value in os.environ,
        and maps to provider name.

        Args:
            manifest: Validated ContextUnityProject instance.

        Returns:
            {provider: api_key} dict.

        Raises:
            ValueError: If model_secret_ref references a non-provider-qualified model.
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

        return secrets

    def validate_service_urls(self, manifest: "ContextUnityProject") -> None:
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
                env_var = _SERVICE_ENV.get(service_name, ("", ""))[0]
                missing.append(f"{service_name} (set {env_var})")

        if missing:
            raise ValueError("Services enabled in manifest but missing URL config: " + ", ".join(missing))


__all__ = ["ProjectBootstrapConfig"]
