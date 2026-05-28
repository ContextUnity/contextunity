"""GCS provider (Google Cloud Storage).
Upload/download files to GCS buckets.
Uses ContextUnit protocol for data transport.
"""

from __future__ import annotations

from typing import Any, Protocol

from contextunity.core import ContextUnit, get_contextunit_logger
from contextunity.core.exceptions import ProviderError

from contextunity.router.core.interfaces import BaseProvider, IRead, IWrite

logger = get_contextunit_logger(__name__)


class GCSBlob(Protocol):
    content_type: str | None
    size: int | None

    def exists(self) -> bool: ...

    def download_as_bytes(self) -> bytes: ...

    def upload_from_string(
        self,
        data: str | bytes,
        content_type: str | None = None,
    ) -> None: ...


class GCSBucket(Protocol):
    def blob(self, blob_name: str) -> GCSBlob: ...


class GCSClient(Protocol):
    def bucket(self, bucket_name: str) -> GCSBucket: ...


class GCSProvider(BaseProvider, IRead, IWrite):
    """Google Cloud Storage provider.

    Reads and writes blobs using ContextUnit payload:
        - payload.bucket: GCS bucket name
        - payload.path: blob path within the bucket
        - payload.content: file content (for write)
        - payload.content_type: MIME type (default: application/octet-stream)
    """

    def __init__(self, *, default_bucket: str = "") -> None:
        """Store the default bucket name; GCS client is created lazily on first use."""
        self._default_bucket = default_bucket
        self._client: GCSClient | None = None

    def _get_client(self) -> GCSClient:
        """Lazily import and return the ``google.cloud.storage`` client.

        Raises:
            ProviderError: If ``google-cloud-storage`` is not installed.
        """
        if self._client is None:
            try:
                import importlib

                storage = importlib.import_module("google.cloud.storage")
                client_class = getattr(storage, "Client")
                client: GCSClient = client_class()
                self._client = client
            except ImportError:
                raise ProviderError(
                    "google-cloud-storage is not installed",
                    code="GCS_MISSING_DEPENDENCY",
                )
        assert self._client is not None
        return self._client

    async def read(
        self,
        query: str,
        *,
        limit: int = 1,
        filters: dict[str, Any] | None = None,
    ) -> list[ContextUnit]:
        """Read a blob from gcs."""
        bucket_name = (filters or {}).get("bucket", self._default_bucket)
        if not bucket_name:
            raise ProviderError("GCS bucket name is required", code="GCS_NO_BUCKET")

        try:
            client = self._get_client()
            bucket = client.bucket(bucket_name)
            blob = bucket.blob(query)

            if not blob.exists():
                return []

            content = blob.download_as_bytes()
            unit = ContextUnit(
                payload={
                    "content": content.decode("utf-8", errors="replace"),
                    "bucket": bucket_name,
                    "path": query,
                    "content_type": blob.content_type or "application/octet-stream",
                    "size": blob.size,
                },
                provenance=["provider:gcs:read"],
            )
            return [unit]

        except Exception as e:
            logger.error("GCS read failed: bucket=%s path=%s error=%s", bucket_name, query, e)
            raise ProviderError(
                f"GCS read failed: {e}",
                code="GCS_READ_ERROR",
            ) from e

    async def write(self, data: ContextUnit) -> None:
        """Write a blob to GCS.

        Args:
            data: ContextUnit with payload containing content, bucket, path.
        """
        payload = data.payload or {}
        content = payload.get("content", "")
        bucket_name = payload.get("bucket", self._default_bucket)
        path = payload.get("path", "")
        content_type = payload.get("content_type", "application/octet-stream")

        if not bucket_name:
            raise ProviderError("GCS bucket name is required", code="GCS_NO_BUCKET")
        if not path:
            raise ProviderError("GCS blob path is required", code="GCS_NO_PATH")

        try:
            client = self._get_client()
            bucket = client.bucket(bucket_name)
            blob = bucket.blob(path)

            if isinstance(content, bytes):
                blob.upload_from_string(content, content_type=content_type)
            else:
                blob.upload_from_string(
                    str(content).encode("utf-8"),
                    content_type=content_type,
                )

            logger.info(
                "GCS write: bucket=%s path=%s size=%d", bucket_name, path, len(str(content))
            )

        except ProviderError:
            raise
        except Exception as e:
            logger.error("GCS write failed: bucket=%s path=%s error=%s", bucket_name, path, e)
            raise ProviderError(
                f"GCS write failed: {e}",
                code="GCS_WRITE_ERROR",
            ) from e

    async def sink(self, unit: ContextUnit) -> None:
        """Sink delegates to write."""
        await self.write(unit)
        return None


__all__ = ["GCSProvider"]
