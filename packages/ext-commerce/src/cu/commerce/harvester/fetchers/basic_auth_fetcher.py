"""
HTTP Fetcher with Basic Authentication.

Extends the standard HTTP fetcher to add Authorization header.

Config keys:
    username_env: str - env var name for username (default: COMMON_USERNAME)
    password_env: str - env var name for password (e.g. GORGANY_PASSWORD)
"""

import base64
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path
from typing import Optional

from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseFetcher
from cu.commerce.harvester.registry import Registry

logger = get_context_unit_logger(__name__)


@Registry.register_fetcher("http_basic_auth")
class BasicAuthFetcher(BaseFetcher):
    """
    HTTP fetcher with Basic Authentication.

    Config options:
    - username_env (str): Env var for username (default: COMMON_USERNAME)
    - password_env (str): Env var for password (required)
    - timeout (int): Request timeout in seconds (default: 30)
    - max_size_mb (int): Max file size in MB (default: 50)
    - retries (int): Number of retries (default: 3)
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        if not url.startswith(("http://", "https://")):
            raise ValueError(f"Invalid URL scheme: {url}")

        username_env = self.config.get("username_env", "COMMON_USERNAME")
        password_env = self.config.get("password_env", "")

        from django.conf import settings

        username = getattr(settings, username_env, "")
        password = getattr(settings, password_env, "")

        if not username or not password:
            raise ValueError(
                f"Credentials not configured. Set {username_env} and {password_env} environment variables."
            )

        timeout = self.config.get("timeout", 30)
        max_size = self.config.get("max_size_mb", 50) * 1024 * 1024
        retries = self.config.get("retries", 3)

        dest_path.parent.mkdir(parents=True, exist_ok=True)

        last_error = None
        for attempt in range(1, retries + 1):
            try:
                return self._download_once(url, dest_path, username, password, timeout, max_size)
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
        self,
        url: str,
        dest_path: Path,
        username: str,
        password: str,
        timeout: int,
        max_size: int,
    ) -> Optional[str]:
        credentials = f"{username}:{password}"
        encoded = base64.b64encode(credentials.encode("utf-8")).decode("utf-8")

        request = urllib.request.Request(url)
        request.add_header("Authorization", f"Basic {encoded}")
        request.add_header(
            "User-Agent",
            "Mozilla/5.0 (compatible; cu.commerce-Harvester/1.0)",
        )

        try:
            with urllib.request.urlopen(request, timeout=timeout) as resp:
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

                logger.info(f"Downloaded {len(data)} bytes from {url}")
                return filename

        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise ConnectionError("Authentication failed - check credentials") from e
            raise ConnectionError(f"Failed to download {url}: HTTP {e.code}") from e
        except urllib.error.URLError as e:
            raise ConnectionError(f"Failed to download {url}: {e}") from e
