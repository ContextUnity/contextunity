"""
Standard HTTP Fetcher.
"""

import logging
import time
import urllib.request
import urllib.error
from pathlib import Path
from email.message import Message
from typing import Optional

from src.harvester.base import BaseFetcher
from src.harvester.registry import Registry

logger = logging.getLogger(__name__)


@Registry.register_fetcher("http")
class HttpFetcher(BaseFetcher):
    """
    Standard HTTP/HTTPS file downloader.

    Config options:
    - timeout (int): Request timeout in seconds (default: 30)
    - max_size_mb (int): Max file size in MB (default: 50)
    - headers (dict): Custom HTTP headers
    - retries (int): Number of retries (default: 3)
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"Invalid URL scheme: {url}")

        timeout = self.config.get("timeout", 30)
        max_size = self.config.get("max_size_mb", 50) * 1024 * 1024
        retries = self.config.get("retries", 3)
        headers = self.config.get("headers", {})

        dest_path.parent.mkdir(parents=True, exist_ok=True)

        last_error = None
        for attempt in range(1, retries + 1):
            try:
                return self._download_once(url, dest_path, timeout, max_size, headers)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last_error = e
                if attempt < retries:
                    delay = 5
                    logger.warning(
                        f"Download attempt {attempt}/{retries} failed for {url}: {e}. Retrying in {delay}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"All {retries} download attempts failed for {url}")

        raise ConnectionError(f"Failed to download {url}: {last_error}")

    def _download_once(
        self, url: str, dest_path: Path, timeout: int, max_size: int, headers: dict
    ) -> Optional[str]:
        request = urllib.request.Request(url)

        # Add headers
        final_headers = {
            "User-Agent": "Mozilla/5.0 (compatible; ContextCommerce-Harvester/1.0)",
            **headers,
        }
        for k, v in final_headers.items():
            request.add_header(k, v)

        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
                # Check size
                content_length = resp.headers.get("Content-Length")
                if content_length and int(content_length) > max_size:
                    raise RuntimeError(
                        f"File too large: {int(content_length)} bytes (max: {max_size})"
                    )

                # Get filename
                filename = None
                cd = resp.headers.get("Content-Disposition")
                if cd:
                    msg = Message()
                    msg.add_header("Content-Disposition", cd)
                    filename = msg.get_param("filename", header="Content-Disposition")

                # Download
                with dest_path.open("wb") as f:
                    downloaded = 0
                    while True:
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        downloaded += len(chunk)
                        if downloaded > max_size:
                            raise RuntimeError(
                                f"File size exceeded limit ({max_size} bytes)"
                            )
                        f.write(chunk)

                logger.info(f"Downloaded {downloaded} bytes from {url}")
                return filename or str(dest_path)

        except urllib.error.URLError as e:
            raise ConnectionError(f"Failed to download {url}: {e}") from e
