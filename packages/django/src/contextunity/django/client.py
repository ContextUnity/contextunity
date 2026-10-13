"""Authenticated Django request access to the shared ContextUnity SDK runtime."""

from __future__ import annotations

from pathlib import Path

from contextunity.core.config import get_core_config
from contextunity.core.config.env import get_env
from contextunity.core.sdk.bootstrap.preparation import prepare_project
from contextunity.core.sdk.client import ContextUnityClient
from contextunity.core.token_utils.contracts import header_value, request_headers, request_meta
from contextunity.core.token_utils.http import build_verifier_backend_from_token_string
from contextunity.core.token_utils.serialization import verify_token_string
from contextunity.core.tokens import ProjectBound

from django.conf import settings
from django.http import HttpRequest


def configured_base_dir() -> str | Path | None:
    """Return Django's configured ``BASE_DIR`` without requiring it when env is set."""
    configured_manifest = (get_env("CU_MANIFEST_PATH", "") or "").strip()
    if configured_manifest or not settings.configured:
        return None
    base_dir = getattr(settings, "BASE_DIR", None)
    if isinstance(base_dir, (str, Path)):
        return base_dir
    return None


def _authorization_bearer(request: HttpRequest) -> str:
    """Extract one non-empty Bearer value from Django's request headers."""
    meta = request_meta(request)
    authorization = header_value(meta, "HTTP_AUTHORIZATION").strip() if meta is not None else ""
    if not authorization:
        headers = request_headers(request)
        authorization = header_value(headers, "authorization").strip() if headers is not None else ""
    scheme, separator, value = authorization.partition(" ")
    if not separator or scheme.casefold() != "bearer" or not value.strip():
        raise PermissionError("A signed ContextUnity Authorization bearer is required")
    return value.strip()


def _verify_request_bearer(bearer: str, *, project_id: str) -> None:
    """Verify the signature and require the exact signed project binding."""
    config = get_core_config()
    backend = build_verifier_backend_from_token_string(
        bearer,
        shield_url=config.shield_url,
        service_name="router",
        config=config,
    )
    if backend is None:
        raise PermissionError("No verifier is available for the signed ContextUnity bearer")

    token = verify_token_string(bearer, backend)
    if token is None:
        raise PermissionError("The ContextUnity bearer signature is invalid")
    if not isinstance(token.project_binding, ProjectBound):
        raise PermissionError("The ContextUnity bearer must carry a signed ProjectBound value")

    key_id = bearer.rsplit(".", 2)[0]
    key_project_id, separator, _key_version = key_id.partition(":")
    if not separator or token.project_binding.project_id != key_project_id:
        raise PermissionError("The signed project binding does not match its verified key owner")
    if token.project_binding.project_id != project_id:
        raise PermissionError("The signed project binding does not match the manifest project id")


def contextunity_client(*, request: HttpRequest) -> ContextUnityClient:
    """Return a request-authenticated client for the Django host's manifest project.

    Args:
        request: Django request carrying a serialized signed Authorization bearer.

    Returns:
        A request-scoped client facade over the process-local project runtime.

    Raises:
        PermissionError: If the request has no valid project-bound bearer or the
            signed project id differs from the manifest's canonical project id.
        ConfigurationError: If the manifest cannot be resolved or validated.
    """
    bearer = _authorization_bearer(request)
    project = prepare_project(base_dir=configured_base_dir())
    _verify_request_bearer(bearer, project_id=project.project_id)
    return ContextUnityClient(
        manifest_path=project.manifest_path,
        project_id=project.project_id,
        router_url=project.router_url,
        bearer=bearer,
    )


__all__ = ["configured_base_dir", "contextunity_client"]
