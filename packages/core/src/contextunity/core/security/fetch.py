"""SSRF-safe HTTP fetch helper.

Builds on the shared URL validation and resolution policy so that any service can fetch a
caller-supplied URL (model media parts, RAG sources, connectors) without
exposing the platform to server-side request forgery. This is the single
shared entry point for "fetch an untrusted URL" across ContextUnity.

Guarantees on every fetch:

- The URL is resolved once and every answer must be public unless local access
  is explicitly enabled. HTTPX connects to the approved numeric address while
  retaining the original HTTP Host and TLS SNI/certificate name.
- Requests use direct egress: environment proxy settings are ignored, and
  callers that require a proxy must provide an approved transport outside this
  untrusted-URL helper.
- Redirects are disabled — a ``3xx`` to an internal host cannot bypass the
  upfront validation.
- Async DNS resolution and the HTTP stage share one deadline. Sync DNS follows
  the operating system resolver timeout; its HTTP-stage deadline can exceed by
  one blocking socket read before it is observed.
- Responses must use identity encoding and are streamed as raw bytes capped at
  ``max_bytes`` before decompression can allocate unbounded memory.

"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Mapping

from contextunity.core.exceptions import ResourceFetchError, SecurityError
from contextunity.core.security.utils import resolve_safe_url

__all__ = [
    "fetch_safe_url",
    "fetch_safe_url_sync",
    "DEFAULT_FETCH_TIMEOUT_S",
    "DEFAULT_MAX_FETCH_BYTES",
]

DEFAULT_FETCH_TIMEOUT_S: float = 15.0
DEFAULT_MAX_FETCH_BYTES: int = 25 * 1024 * 1024  # 25 MiB


def _request_headers(headers: Mapping[str, str] | None, host_header: str) -> dict[str, str]:
    """Keep caller headers while forcing a safe Host and identity encoding."""
    request_headers = {
        key: value for key, value in (headers or {}).items() if key.lower() not in {"accept-encoding", "host"}
    }
    request_headers["Host"] = host_header
    request_headers["Accept-Encoding"] = "identity"
    return request_headers


def _reject_encoded_response(content_encoding: str | None) -> None:
    """Reject content encodings because even a small compressed body may expand."""
    if content_encoding is not None and content_encoding.strip().lower() != "identity":
        raise SecurityError("Refusing non-identity Content-Encoding for a caller-supplied URL")


async def fetch_safe_url(
    url: object,
    *,
    allow_local: bool = False,
    timeout_s: float = DEFAULT_FETCH_TIMEOUT_S,
    max_bytes: int = DEFAULT_MAX_FETCH_BYTES,
    headers: Mapping[str, str] | None = None,
) -> bytes:
    """Validate *url* against the SSRF policy, then fetch it with bounds.

    Args:
        url: Caller-supplied URL string (untrusted).
        allow_local: Permit loopback/private/metadata targets. Dev-only;
            defaults to ``False`` (fail closed).
        timeout_s: Total fetch deadline in seconds. The synchronous path can
            exceed it by one blocking socket read.
        max_bytes: Hard cap on the response body size.
        headers: Optional request headers, for example a service User-Agent.

    Returns:
        The response body as raw bytes.

    Raises:
        SecurityError: The URL fails SSRF validation, the server answers with a
            redirect, or the body exceeds ``max_bytes``.
        ResourceFetchError: Transport failure, timeout, or non-2xx status. The
            message is safe to surface — it never echoes the resolved address.
    """
    import httpx

    try:
        async with asyncio.timeout(timeout_s):
            safe_url, peer, server_name, host_header = await asyncio.to_thread(
                resolve_safe_url,
                url,
                allow_local,
            )
            target_url = httpx.URL(safe_url).copy_with(host=peer)
            request_headers = _request_headers(headers, host_header)
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(timeout_s),
                follow_redirects=False,
                trust_env=False,
            ) as client:
                async with client.stream(
                    "GET",
                    target_url,
                    headers=request_headers,
                    extensions={"sni_hostname": server_name},
                ) as response:
                    if response.is_redirect:
                        raise SecurityError("Refusing to follow a redirect while fetching a caller-supplied URL")
                    if response.status_code >= 400:
                        raise ResourceFetchError(f"Upstream returned HTTP {response.status_code}")
                    _reject_encoded_response(response.headers.get("content-encoding"))

                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in response.aiter_raw():
                        total += len(chunk)
                        if total > max_bytes:
                            raise SecurityError(f"Response body exceeded the {max_bytes}-byte limit")
                        chunks.append(chunk)
                    return b"".join(chunks)
    except TimeoutError as exc:
        raise ResourceFetchError(f"Failed to fetch remote resource: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        # Transport/timeout failure — wrap without leaking internal details.
        raise ResourceFetchError(f"Failed to fetch remote resource: {type(exc).__name__}") from exc


def fetch_safe_url_sync(
    url: object,
    *,
    allow_local: bool = False,
    timeout_s: float = DEFAULT_FETCH_TIMEOUT_S,
    max_bytes: int = DEFAULT_MAX_FETCH_BYTES,
    headers: Mapping[str, str] | None = None,
) -> bytes:
    """Synchronous variant of :func:`fetch_safe_url` for sync ingestion paths.

    DNS follows the operating system resolver timeout. After resolution, the
    HTTP stage uses ``timeout_s`` as a deadline and can exceed it by one
    blocking socket read before the next raw-chunk check.
    """
    safe_url, peer, server_name, host_header = resolve_safe_url(url, allow_local)

    import httpx

    target_url = httpx.URL(safe_url).copy_with(host=peer)
    request_headers = _request_headers(headers, host_header)
    deadline = time.monotonic() + timeout_s
    try:
        with httpx.Client(
            timeout=httpx.Timeout(timeout_s),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            with client.stream(
                "GET",
                target_url,
                headers=request_headers,
                extensions={"sni_hostname": server_name},
            ) as response:
                if response.is_redirect:
                    raise SecurityError("Refusing to follow a redirect while fetching a caller-supplied URL")
                if response.status_code >= 400:
                    raise ResourceFetchError(f"Upstream returned HTTP {response.status_code}")
                _reject_encoded_response(response.headers.get("content-encoding"))

                chunks: list[bytes] = []
                total = 0
                if time.monotonic() >= deadline:
                    raise TimeoutError
                for chunk in response.iter_raw():
                    total += len(chunk)
                    if total > max_bytes:
                        raise SecurityError(f"Response body exceeded the {max_bytes}-byte limit")
                    if time.monotonic() >= deadline:
                        raise TimeoutError
                    chunks.append(chunk)
                return b"".join(chunks)
    except TimeoutError as exc:
        raise ResourceFetchError(f"Failed to fetch remote resource: {type(exc).__name__}") from exc
    except httpx.HTTPError as exc:
        raise ResourceFetchError(f"Failed to fetch remote resource: {type(exc).__name__}") from exc
