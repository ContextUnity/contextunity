"""GCS storage tools for Dispatcher Agent.

Exposes Google Cloud Storage operations as LangChain tools.
Uses the GCSProvider (ContextUnit protocol) under the hood.

Tools:
    gcs_upload   — Upload content to a GCS bucket
    gcs_download — Download content from a GCS bucket
    gcs_list     — List blobs in a GCS bucket
"""

from __future__ import annotations

import asyncio

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.authz import resolve_token_tenant
from contextunity.core.exceptions import SecurityError
from contextunity.core.project_binding import ProjectBound
from contextunity.core.sdk.payload import get_int, get_str

from contextunity.router.langchain_boundaries import tool
from contextunity.router.modules.tools import register_tool
from contextunity.router.modules.tools.auth_context import resolve_tool_context_token
from contextunity.router.modules.tools.schemas import GCSResult

logger = get_contextunit_logger(__name__)


def _get_default_bucket() -> str:
    """Get default GCS bucket from config."""
    from contextunity.router.core import get_core_config

    return get_core_config().router.gcs_default_bucket


def _check_relative_path(path: str, *, allow_empty: bool) -> None:
    """Reject absolute, traversal, empty-segment, or backslash paths."""
    if not path:
        if allow_empty:
            return
        raise SecurityError("GCS path must not be empty")
    segments = path.split("/")
    if allow_empty and segments[-1] == "":
        segments = segments[:-1]  # list prefixes may end with "/"
    if path.startswith("/") or "\\" in path or any(seg in ("", ".", "..") for seg in segments):
        raise SecurityError(f"GCS path {path!r} escapes the project storage scope")


def _scope_prefix() -> str:
    """Return ``{tenant}/{project}/`` from the verified execution token.

    Raises:
        SecurityError: When no verified token, single tenant, or project binding
            is available, or either identifier is not a single path segment.
    """
    token = resolve_tool_context_token()
    binding = token.project_binding
    if not isinstance(binding, ProjectBound):
        raise SecurityError("GCS tools require a project-bound execution token")
    tenant_id = resolve_token_tenant(token, boundary="GCS tool")
    for segment in (tenant_id, binding.project_id):
        if segment in ("", "*", ".", "..") or "/" in segment or "\\" in segment:
            raise SecurityError("GCS tools require concrete single-segment tenant and project ids")
    return f"{tenant_id}/{binding.project_id}/"


def _scoped_name(path: str) -> str:
    """Confine an agent-supplied relative blob path under the verified scope prefix."""
    _check_relative_path(path, allow_empty=False)
    return _scope_prefix() + path


@tool
async def gcs_upload(
    content: str,
    path: str,
    bucket: str = "",
    content_type: str = "text/plain",
) -> GCSResult:
    """Upload content to Google Cloud Storage.

    Use this tool to save files, exports, reports, or any data to GCS.

    Args:
        content: Text content to upload.
        path: Blob path relative to the caller's project storage scope
            (e.g., "exports/report.csv").
        bucket: GCS bucket name. Uses default if not specified.
        content_type: MIME type of the content.

    Returns:
        Dictionary with upload status and GCS URI, or an error when the path
        leaves the caller's ``{tenant}/{project}/`` scope.
    """

    from contextunity.router.modules.providers.storage.gcs import GCSProvider

    try:
        blob_name = _scoped_name(path)
    except SecurityError as e:
        return GCSResult(success=False, status="error", error=e.message)

    _default = _get_default_bucket()
    if bucket and bucket != _default:
        return GCSResult(
            success=False,
            status="error",
            error=f"Access denied: cannot upload to arbitrary bucket '{bucket}'.",
        )
    bucket = _default

    if not bucket:
        return GCSResult(
            success=False,
            status="error",
            error="No GCS bucket specified. Set GCS_DEFAULT_BUCKET env.",
        )

    provider = GCSProvider(default_bucket=bucket)

    unit = ContextUnit(
        payload={
            "content": content,
            "bucket": bucket,
            "path": blob_name,
            "content_type": content_type,
        },
        provenance=["tool:gcs_upload"],
    )

    try:
        await provider.write(unit)
        gcs_uri = f"gs://{bucket}/{blob_name}"
        return GCSResult(
            success=True,
            status="uploaded",
            gcs_uri=gcs_uri,
            path=path,
            bucket=bucket,
            size=len(content),
        )
    except Exception as e:
        logger.error("GCS upload failed: %s", e)
        return GCSResult(success=False, status="error", error=str(e))


@tool
async def gcs_download(
    path: str,
    bucket: str = "",
) -> GCSResult:
    """Download content from Google Cloud Storage.

    Use this tool to read files from GCS buckets.

    Args:
        path: Blob path relative to the caller's project storage scope
            (e.g., "exports/report.csv").
        bucket: GCS bucket name. Uses default if not specified.

    Returns:
        Dictionary with content and metadata, or an error when the path leaves
        the caller's ``{tenant}/{project}/`` scope.
    """

    from contextunity.router.modules.providers.storage.gcs import GCSProvider

    try:
        blob_name = _scoped_name(path)
    except SecurityError as e:
        return GCSResult(success=False, status="error", error=e.message)

    _default = _get_default_bucket()
    if bucket and bucket != _default:
        return GCSResult(
            success=False,
            status="error",
            error=f"Access denied: cannot download from arbitrary bucket '{bucket}'.",
        )
    bucket = _default

    if not bucket:
        return GCSResult(
            success=False,
            status="error",
            error="No GCS bucket specified. Set GCS_DEFAULT_BUCKET env.",
        )

    provider = GCSProvider(default_bucket=bucket)

    try:
        results = await provider.read(blob_name, filters={"bucket": bucket})
        if not results:
            return GCSResult(success=True, status="not_found", path=path, bucket=bucket)

        unit = results[0]
        payload = unit.payload or {}
        return GCSResult(
            success=True,
            status="downloaded",
            content=get_str(payload, "content"),
            path=path,
            bucket=bucket,
            content_type=get_str(payload, "content_type"),
            size=get_int(payload, "size"),
        )
    except Exception as e:
        logger.error("GCS download failed: %s", e)
        return GCSResult(success=False, status="error", error=str(e))


@tool
async def gcs_list(
    prefix: str = "",
    bucket: str = "",
    max_results: int = 50,
) -> GCSResult:
    """List blobs in a Google Cloud Storage bucket.

    Use this tool to browse available files in a GCS bucket.

    Args:
        prefix: Path prefix relative to the caller's project storage scope
            (e.g., "exports/").
        bucket: GCS bucket name. Uses default if not specified.
        max_results: Maximum number of blobs to return.

    Returns:
        Dictionary with blob names relative to the caller's scope and metadata,
        or an error when the prefix leaves the ``{tenant}/{project}/`` scope.
    """
    try:
        _check_relative_path(prefix, allow_empty=True)
        scope = _scope_prefix()
    except SecurityError as e:
        return GCSResult(success=False, status="error", error=e.message)
    scoped_prefix = scope + prefix

    _default = _get_default_bucket()
    if bucket and bucket != _default:
        return GCSResult(
            success=False,
            status="error",
            error=f"Access denied: cannot list arbitrary bucket '{bucket}'.",
        )
    bucket = _default

    if not bucket:
        return GCSResult(
            success=False,
            status="error",
            error="No GCS bucket specified. Set GCS_DEFAULT_BUCKET env.",
        )

    try:
        from contextunity.router.modules.providers.storage.gcs import list_gcs_blobs

        items = await asyncio.to_thread(
            list_gcs_blobs, bucket, prefix=scoped_prefix, max_results=max_results
        )
        for item in items:
            item["name"] = item["name"].removeprefix(scope)

        return GCSResult(
            success=True,
            status="ok",
            bucket=bucket,
            prefix=prefix,
            count=len(items),
            blobs=items,
        )

    except ImportError:
        return GCSResult(
            success=False,
            status="error",
            error="google-cloud-storage is not installed",
        )
    except Exception as e:
        logger.error("GCS list failed: %s", e)
        return GCSResult(success=False, status="error", error=str(e))


# ── Auto-register tools ──────────────────────────────────────────

register_tool(gcs_upload, permission="storage:write", effect_policy="effectful")
register_tool(gcs_download, permission="storage:read", effect_policy="read_only")
register_tool(gcs_list, permission="storage:read", effect_policy="read_only")

logger.info("Registered 3 GCS storage tools")

__all__ = ["gcs_upload", "gcs_download", "gcs_list"]
