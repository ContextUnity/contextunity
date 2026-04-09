"""
HTTP Fetcher with API Key authentication.

Appends an API key as a query parameter to the URL.

Config keys:
    api_key_env: str - env var name for the API key (e.g. MANTIS_API_KEY)
    api_key_param: str - query parameter name (default: "key")
"""

import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Optional

from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseFetcher
from cu.commerce.harvester.registry import Registry

logger = get_context_unit_logger(__name__)


@Registry.register_fetcher("api_key")
class ApiKeyFetcher(BaseFetcher):
    """
    HTTP fetcher that adds an API key as a query parameter.

    Config options:
    - api_key_env (str): Env var containing the API key (required)
    - api_key_param (str): Query parameter name (default: "key")
    - timeout (int): Request timeout (default: 30)
    - max_size_mb (int): Max file size in MB (default: 50)
    - retries (int): Number of retries (default: 3)
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        api_key_env = self.config.get("api_key_env", "")
        api_key_param = self.config.get("api_key_param", "key")

        from django.conf import settings

        api_key = getattr(settings, api_key_env, "")
        if not api_key:
            raise ValueError(f"API key not configured. Set {api_key_env} environment variable.")

        # Append API key to URL
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        query[api_key_param] = [api_key]
        final_url = urllib.parse.urlunparse(parsed._replace(query=urllib.parse.urlencode(query, doseq=True)))

        timeout = self.config.get("timeout", 30)
        max_size = self.config.get("max_size_mb", 50) * 1024 * 1024
        retries = self.config.get("retries", 3)

        dest_path.parent.mkdir(parents=True, exist_ok=True)

        # Log without API key
        safe_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        last_error = None
        for attempt in range(1, retries + 1):
            try:
                return self._download_once(final_url, dest_path, timeout, max_size)
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                last_error = e
                if attempt < retries:
                    delay = 5
                    logger.warning(
                        f"Download attempt {attempt}/{retries} failed for {safe_url}: {e}. Retrying in {delay}s..."
                    )
                    time.sleep(delay)
                else:
                    logger.error(f"All {retries} download attempts failed for {safe_url}")

        raise ConnectionError(f"Failed to download {safe_url}: {last_error}")

    def _download_once(
        self,
        url: str,
        dest_path: Path,
        timeout: int,
        max_size: int,
    ) -> Optional[str]:
        req = urllib.request.Request(url, headers={"User-Agent": "cu.commerce-Harvester/1.0"})

        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                content_length = resp.headers.get("Content-Length")
                if content_length and int(content_length) > max_size:
                    raise RuntimeError(f"File too large: {int(content_length)} bytes")

                filename = None
                cd = resp.headers.get("Content-Disposition")
                if cd:
                    msg = Message()
                    msg.add_header("Content-Disposition", cd)
                    filename = msg.get_param("filename", header="Content-Disposition")

                data = resp.read(max_size + 1)
                if len(data) > max_size:
                    raise RuntimeError(f"File exceeded size limit ({max_size} bytes)")

                with dest_path.open("wb") as f:
                    f.write(data)

                logger.info(f"Downloaded {len(data)} bytes")
                return filename

        except urllib.error.URLError as e:
            raise ConnectionError(f"Download failed: {e}") from e
