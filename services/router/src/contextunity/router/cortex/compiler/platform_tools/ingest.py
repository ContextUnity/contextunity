"""Router File Download platform tool — generic file acquisition for LangGraph agents.

Registers 1 self-hosted tool: ``router_file_download``.

This tool downloads files via HTTP(S) with optional authentication.
It is NOT called by Commerce or Traverse — those use their own fetcher
infrastructure. This exists so LangGraph agents can download files
during orchestration (e.g., RAG ingestion, data collection).

Architecture:
    Executor(state, config) → reads URL from state → download → writes content to state

Security:
    - Requires ``router:execute`` scope
    - Config schema: frozen=True, extra=forbid
    - Credentials resolved via state (manifest config), NOT hardcoded
    - Size limits enforced

Uses stdlib urllib only — zero external dependencies.
"""

from __future__ import annotations

import base64
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from typing import TYPE_CHECKING, Any, Literal

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import PlatformServiceError
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from contextunity.router.cortex.compiler.platform_registry import (
        PlatformToolRegistry,
    )

logger = get_contextunit_logger(__name__)


# ── Config Schema ───────────────────────────────────────────────────


class FileDownloadConfig(BaseModel, frozen=True):
    """Config for router_file_download tool."""

    model_config = {"extra": "forbid"}

    url_key: str = Field(
        default="download_url",
        description="State key holding the URL to download",
    )
    output_key: str = Field(
        default="downloaded_content",
        description="State key for output (base64-encoded bytes or text)",
    )
    auth_mode: Literal["none", "basic", "api_key"] = Field(
        default="none",
        description="Authentication mode",
    )
    username_key: str = Field(
        default="download_username",
        description="State key for username (basic auth)",
    )
    password_key: str = Field(
        default="download_password",
        description="State key for password (basic auth)",
    )
    api_key_key: str = Field(
        default="download_api_key",
        description="State key for API key",
    )
    api_key_param: str = Field(
        default="key",
        description="Query parameter name for API key",
    )
    timeout: int = Field(default=30, ge=5, le=300)
    max_size_mb: int = Field(default=50, ge=1, le=500)
    retries: int = Field(default=3, ge=1, le=10)
    output_format: Literal["base64", "text"] = Field(
        default="text",
        description="Output format: 'text' for UTF-8 decoded, 'base64' for binary",
    )


# ── Executor ────────────────────────────────────────────────────────


async def _router_file_download_executor(
    state: dict[str, Any], config: FileDownloadConfig
) -> dict[str, Any]:
    """Download a file from a URL with optional authentication.

    Reads URL from state[config.url_key], downloads content,
    and writes result to state[config.output_key].
    """
    try:
        url = state.get(config.url_key, "")
        if not url:
            raise PlatformServiceError(
                message=(
                    f"router_file_download: no URL found in "
                    f"state['{config.url_key}']"
                ),
                tool_binding="router_file_download",
            )

        if not url.startswith(("http://", "https://")):
            raise PlatformServiceError(
                message=f"router_file_download: invalid URL scheme: {url}",
                tool_binding="router_file_download",
            )

        # Build request with auth
        request = urllib.request.Request(url)
        request.add_header(
            "User-Agent",
            "Mozilla/5.0 (compatible; contextunity-router/1.0)",
        )

        if config.auth_mode == "basic":
            username = state.get(config.username_key, "")
            password = state.get(config.password_key, "")
            if username and password:
                credentials = f"{username}:{password}"
                encoded = base64.b64encode(
                    credentials.encode("utf-8")
                ).decode("utf-8")
                request.add_header("Authorization", f"Basic {encoded}")

        elif config.auth_mode == "api_key":
            api_key = state.get(config.api_key_key, "")
            if api_key:
                parsed = urllib.parse.urlparse(url)
                query = urllib.parse.parse_qs(
                    parsed.query, keep_blank_values=True
                )
                query[config.api_key_param] = [api_key]
                url = urllib.parse.urlunparse(
                    parsed._replace(
                        query=urllib.parse.urlencode(query, doseq=True)
                    )
                )
                request = urllib.request.Request(url)
                request.add_header(
                    "User-Agent",
                    "Mozilla/5.0 (compatible; contextunity-router/1.0)",
                )

        max_bytes = config.max_size_mb * 1024 * 1024

        # Download with retry
        last_error: Exception | None = None
        for attempt in range(1, config.retries + 1):
            try:
                with urllib.request.urlopen(
                    request, timeout=config.timeout
                ) as resp:
                    data = resp.read(max_bytes + 1)
                    if len(data) > max_bytes:
                        raise PlatformServiceError(
                            message=(
                                f"File exceeds {config.max_size_mb}MB limit"
                            ),
                            tool_binding="router_file_download",
                        )

                    # Extract filename from Content-Disposition
                    filename = None
                    cd = resp.headers.get("Content-Disposition")
                    if cd:
                        msg = Message()
                        msg.add_header("Content-Disposition", cd)
                        filename = msg.get_param(
                            "filename", header="Content-Disposition"
                        )

                    content_type = resp.headers.get("Content-Type", "")

                    # Format output
                    if config.output_format == "base64":
                        content = base64.b64encode(data).decode("ascii")
                    else:
                        content = data.decode("utf-8", errors="replace")

                    logger.info(
                        "Downloaded %d bytes from %s", len(data), url
                    )

                    return {
                        config.output_key: content,
                        "download_metadata": {
                            "url": url,
                            "size_bytes": len(data),
                            "content_type": content_type,
                            "filename": filename,
                        },
                    }

            except PlatformServiceError:
                raise
            except (urllib.error.URLError, TimeoutError) as e:
                last_error = e
                if attempt < config.retries:
                    time.sleep(min(attempt * 2, 10))
                    continue

        raise PlatformServiceError(
            message=(
                f"Failed to download {url} after {config.retries} "
                f"attempts: {last_error}"
            ),
            tool_binding="router_file_download",
        )

    except PlatformServiceError:
        raise
    except Exception as exc:
        raise PlatformServiceError(
            message="router_file_download execution failed",
            tool_binding="router_file_download",
        ) from exc


# ── Registration ────────────────────────────────────────────────────


def register_ingest_tools(registry: PlatformToolRegistry) -> None:
    """Register file download tools into a PlatformToolRegistry."""
    registry.register(
        binding="router_file_download",
        executor=_router_file_download_executor,
        config_schema=FileDownloadConfig,
        required_scopes=["router:execute"],
    )


__all__ = [
    "register_ingest_tools",
    "FileDownloadConfig",
]
