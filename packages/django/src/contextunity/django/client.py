"""Authenticated Django request access to the shared ContextUnity SDK runtime."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from contextunity.core.config import get_core_config
from contextunity.core.config.env import get_env
from contextunity.core.sdk.bootstrap.preparation import PreparedProject, prepare_project
from contextunity.core.sdk.client import (
    ContextUnityClient,
    close_contextunity_runtimes,
    initialize_contextunity_runtime,
)
from contextunity.core.token_utils.contracts import header_value, request_headers, request_meta
from contextunity.core.token_utils.http import build_verifier_backend_from_token_string
from contextunity.core.token_utils.serialization import verify_token_string
from contextunity.core.tokens import ProjectBound

from django.conf import settings
from django.http import HttpRequest

logger = logging.getLogger("contextunity.django.client")

_CACHE_LOCK = threading.Lock()
_PREPARED: dict[tuple[str, str | None, str, str], PreparedProject] = {}  # holds the latest project only


def _base_dir_for(manifest_env: str) -> str | Path | None:
    if manifest_env or not settings.configured:
        return None
    base_dir = getattr(settings, "BASE_DIR", None)
    return base_dir if isinstance(base_dir, (str, Path)) else None


def configured_base_dir() -> str | Path | None:
    """Return Django's configured ``BASE_DIR`` without requiring it when env is set."""
    return _base_dir_for(get_env("CU_MANIFEST_PATH", "") or "")


def _config_snapshot() -> tuple[tuple[str, str | None, str, str], str | Path | None]:
    """Read the configuration once: the cache key and ``BASE_DIR``.

    The key ends with the resolved manifest path, which identifies the file and never selects it.
    """
    manifest_env = get_env("CU_MANIFEST_PATH", "") or ""
    base_dir = _base_dir_for(manifest_env)
    resolved_base = str(Path(base_dir).expanduser().resolve()) if base_dir is not None else None
    manifest = Path(manifest_env) if base_dir is None else Path(base_dir, "contextunity.project.yaml")
    expected_manifest = str(manifest.expanduser().resolve())
    return (manifest_env, resolved_base, get_core_config().router_url, expected_manifest), base_dir


def _get_prepared_project() -> PreparedProject:
    """Return the host's prepared project, loading the manifest only once per configuration.

    A change of ``CU_MANIFEST_PATH``, resolved ``BASE_DIR`` (when ``CU_MANIFEST_PATH`` is unset), the Router URL, or
    the target of a manifest symlink drops the cached project before the new load, and so does a configuration that
    cannot be read or resolved. Concurrent callers share one load.
    Errors and projects loaded while the configuration changed are not cached. Edits to the manifest file take effect
    after ``clear_prepared_project_cache`` or a runtime shutdown.
    """
    with _CACHE_LOCK:
        try:
            key, base_dir = _config_snapshot()
        except Exception:
            _PREPARED.clear()
            raise
        if (project := _PREPARED.get(key)) is None:
            _PREPARED.clear()
            project = prepare_project(base_dir=base_dir, manifest_path=key[0])
            loaded = project.manifest_path, project.router_url
            if loaded == (key[3], key[2]) and _config_snapshot()[0] == key:
                _PREPARED[key] = project
        return project


def clear_prepared_project_cache() -> None:
    """Forget the prepared project, so that its next use loads the manifest again."""
    with _CACHE_LOCK:
        _PREPARED.clear()


def start_project_runtime() -> None:
    """Prepare the host project and start its process-local SDK runtime; blocks the calling thread."""
    project = _get_prepared_project()
    initialize_contextunity_runtime(
        manifest_path=project.manifest_path,
        project_id=project.project_id,
        router_url=project.router_url,
    )


def close_project_runtimes() -> None:
    """Close all process-local SDK runtimes and forget the prepared project; blocks the calling thread.

    Raises ``RuntimeError`` when a runtime does not stop within its time bound.
    """
    try:
        closed = close_contextunity_runtimes()
    finally:
        clear_prepared_project_cache()
    if closed is not True:
        logger.error("ContextUnity runtimes did not stop within the shutdown time bound")
        raise RuntimeError("ContextUnity runtime shutdown did not finish in time")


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
    project = _get_prepared_project()
    _verify_request_bearer(bearer, project_id=project.project_id)
    return ContextUnityClient(
        manifest_path=project.manifest_path,
        project_id=project.project_id,
        router_url=project.router_url,
        bearer=bearer,
    )


__all__ = [
    "clear_prepared_project_cache",
    "close_project_runtimes",
    "configured_base_dir",
    "contextunity_client",
    "start_project_runtime",
]
