"""
HTTP Fetcher with HTML Form Login (CSRF / Session).

Logs in via an HTML form, then downloads a file using the authenticated session.

Config keys:
    login_url: str - URL of the login page
    username_env: str - env var for username (default: COMMON_USERNAME)
    password_env: str - env var for password (required)
    csrf_field: str - CSRF hidden input name (default: "_token")
    username_field: str - form username field name (default: "email")
    password_field: str - form password field name (default: "password")
    extra_fields: dict - additional form fields to submit
    login_check_text: str - text indicating still on login page (failed)
    file_link_pattern: str - regex to find file URL in post-login page (optional)
"""

import http.cookiejar
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseFetcher
from cu.commerce.harvester.registry import Registry

logger = get_context_unit_logger(__name__)


@Registry.register_fetcher("form_login")
class FormLoginFetcher(BaseFetcher):
    """
    Fetcher that authenticates via HTML form POST, then downloads file.

    Supports CSRF token extraction, session cookies, and optional
    file link scraping from post-login pages.
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        login_url = self.config.get("login_url", "")
        if not login_url:
            raise ValueError("login_url is required in config")

        username_env = self.config.get("username_env", "COMMON_USERNAME")
        password_env = self.config.get("password_env", "")

        from django.conf import settings

        username = getattr(settings, username_env, "")
        password = getattr(settings, password_env, "")

        if not password:
            raise ValueError(f"Password not configured. Set {password_env} environment variable.")

        csrf_field = self.config.get("csrf_field", "_token")
        username_field = self.config.get("username_field", "email")
        password_field = self.config.get("password_field", "password")
        extra_fields = self.config.get("extra_fields", {})
        login_check_text = self.config.get("login_check_text", "")
        file_link_pattern = self.config.get("file_link_pattern", "")

        # Setup cookie jar for session management
        cj = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
        opener.addheaders = [
            (
                "User-Agent",
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            ),
            ("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"),
            ("Accept-Language", "uk-UA,uk;q=0.9,en;q=0.8"),
        ]

        # Step 1: Get login page and extract CSRF token
        logger.info(f"Fetching login page: {login_url}")
        try:
            with opener.open(login_url) as response:
                html = response.read().decode("utf-8", errors="ignore")
        except Exception as e:
            raise ConnectionError(f"Failed to fetch login page: {e}") from e

        # Extract CSRF token
        csrf_token = None
        if csrf_field:
            pattern = rf'<input[^>]*name=["\']({re.escape(csrf_field)})["\'][^>]*value=["\']([^"\']+)["\']'
            match = re.search(pattern, html)
            if not match:
                # Try reversed order (value before name)
                pattern = rf'<input[^>]*value=["\']([^"\']+)["\'][^>]*name=["\']({re.escape(csrf_field)})["\']'
                match = re.search(pattern, html)
                if match:
                    csrf_token = match.group(1)
            else:
                csrf_token = match.group(2)

        # Step 2: Login
        form_data = {}
        if csrf_field and csrf_token:
            form_data[csrf_field] = csrf_token
        if username and username_field:
            form_data[username_field] = username
        form_data[password_field] = password
        form_data.update(extra_fields)

        login_data = urllib.parse.urlencode(form_data).encode("utf-8")

        logger.info(f"Logging in to {login_url}")
        try:
            with opener.open(login_url, data=login_data) as response:
                post_login_html = response.read().decode("utf-8", errors="ignore")
                if login_check_text and login_check_text in post_login_html:
                    raise ValueError("Login failed - still on login page. Check credentials.")
        except urllib.error.HTTPError as e:
            if e.code in (302, 303):
                # Redirect expected after successful login
                post_login_html = ""
            else:
                raise ConnectionError(f"Login failed with HTTP {e.code}") from e
        except ValueError:
            raise
        except Exception as e:
            raise ConnectionError(f"Login failed: {e}") from e

        # Step 3: Resolve actual file URL (may need scraping)
        download_url = url
        if file_link_pattern and post_login_html:
            match = re.search(file_link_pattern, post_login_html, re.IGNORECASE)
            if match:
                file_rel_url = match.group(1)
                download_url = urllib.parse.urljoin(login_url, file_rel_url)
                logger.info(f"Found file link: {download_url}")

        # Step 4: Download the file
        logger.info(f"Downloading from {download_url}")

        original_filename = Path(urllib.parse.urlparse(download_url).path).name
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        try:
            with opener.open(download_url) as response:
                content_type = response.headers.get("Content-Type", "")
                file_data = response.read()

                if "text/html" in content_type:
                    content_str = file_data.decode("utf-8", errors="ignore")
                    if login_check_text and login_check_text in content_str:
                        raise ConnectionError("Session expired or login failed")

            with dest_path.open("wb") as f:
                f.write(file_data)

            logger.info(f"Downloaded {len(file_data)} bytes to {dest_path}")
            return original_filename

        except ConnectionError:
            raise
        except Exception as e:
            raise ConnectionError(f"Failed to download {download_url}: {e}") from e
