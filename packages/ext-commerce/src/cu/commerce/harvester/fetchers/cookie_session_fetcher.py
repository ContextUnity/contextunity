"""
HTTP Fetcher with Cookie-based Session.

Downloads files using a pre-shared session cookie.
Handles ZIP extraction automatically.

Config keys:
    cookie_env: str - env var containing the cookie value
    cookie_name: str - cookie name (default: "session")
    cookie_domain: str - cookie domain
    expect_zip: bool - whether response is a ZIP file (default: false)
    extract_format: str - file type to extract from ZIP ("xls", "xml", etc.)
"""

import zipfile
from pathlib import Path
from typing import Optional

import requests
from cu.core import get_context_unit_logger

from cu.commerce.harvester.base import BaseFetcher
from cu.commerce.harvester.registry import Registry

logger = get_context_unit_logger(__name__)


@Registry.register_fetcher("cookie_session")
class CookieSessionFetcher(BaseFetcher):
    """
    Fetcher that uses a pre-shared session cookie for authentication.

    Supports automatic ZIP extraction.
    """

    def fetch(self, url: str, dest_path: Path, **kwargs) -> Optional[str]:
        cookie_env = self.config.get("cookie_env", "")
        cookie_name = self.config.get("cookie_name", "session")
        cookie_domain = self.config.get("cookie_domain", "")
        expect_zip = self.config.get("expect_zip", False)
        extract_format = self.config.get("extract_format", "")
        dealer_code = self.config.get("dealer_code", "")

        # Try Dealer DB credential first, then env var
        cookie_value = self._get_cookie_from_db(dealer_code)
        if not cookie_value:
            from django.conf import settings
        cookie_value = getattr(settings, cookie_env, "")
        if not cookie_value:
            raise ValueError(
                f"Session cookie not configured. Set {cookie_env} environment variable "
                f"or update credential in Dealer admin for '{dealer_code}'."
            )

        # Create session with cookie
        session = requests.Session()
        if cookie_domain:
            session.cookies.set(cookie_name, cookie_value, domain=cookie_domain)
        else:
            session.cookies.set(cookie_name, cookie_value)

        session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "uk-UA,uk;q=0.9,en;q=0.8",
                "Referer": f"https://{cookie_domain}/" if cookie_domain else url,
            }
        )

        logger.info(f"Downloading from {url}")
        logger.debug(f"Cookie: {cookie_name}={cookie_value[:8]}... (len={len(cookie_value)}, domain={cookie_domain})")

        try:
            response = session.get(url, allow_redirects=True, timeout=120)
            response.raise_for_status()
        except requests.RequestException as e:
            raise ConnectionError(f"Failed to download from {url}: {e}") from e

        # Check for redirect to login page
        if "login" in response.url.lower():
            raise ConnectionError("Session expired - redirected to login page.")

        content_type = response.headers.get("Content-Type", "")
        if "text/html" in content_type:
            if "login" in response.text.lower() or "captcha" in response.text.lower():
                raise ConnectionError("Session expired or invalid cookie.")

        dest_path.parent.mkdir(parents=True, exist_ok=True)
        logger.info(f"Downloaded {len(response.content)} bytes")

        # Handle ZIP extraction
        if expect_zip or self._looks_like_zip(response.content):
            return self._extract_from_zip(response.content, dest_path, extract_format, url)

        # Direct file write
        with dest_path.open("wb") as f:
            f.write(response.content)

        return str(dest_path.name)

    def _get_cookie_from_db(self, dealer_code: str) -> str:
        """Try to read cookie from Dealer.credential_value in DB."""
        if not dealer_code:
            return ""
        try:
            from django.utils import timezone

            from cu.commerce.harvester.models import Dealer

            dealer = Dealer.objects.filter(code=dealer_code).first()
            if not dealer or not dealer.credential_value:
                return ""
            # Check expiration
            if dealer.credential_expires_at and dealer.credential_expires_at < timezone.now():
                logger.warning(
                    "Credential for %s expired at %s",
                    dealer_code,
                    dealer.credential_expires_at,
                )
                return ""
            return dealer.credential_value
        except Exception:
            return ""

    def _looks_like_zip(self, data: bytes) -> bool:
        """Check if data starts with ZIP magic bytes."""
        return data[:4] == b"PK\x03\x04"

    def _extract_from_zip(
        self,
        zip_data: bytes,
        dest_path: Path,
        extract_format: str,
        url: str,
    ) -> str:
        """Extract a file from ZIP archive."""
        zip_path = dest_path.with_suffix(".zip")
        with zip_path.open("wb") as f:
            f.write(zip_data)

        original_filename = None
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                # Determine what to extract
                if extract_format:
                    target_ext = f".{extract_format.lstrip('.')}"
                    # Also check from URL
                    if "/xls" in url.lower():
                        target_ext = ".xls"
                    elif "/xml" in url.lower():
                        target_ext = ".xml"
                else:
                    # Auto-detect from URL
                    if "/xls" in url.lower():
                        target_ext = ".xls"
                    elif "/xml" in url.lower():
                        target_ext = ".xml"
                    else:
                        # Take first file
                        target_ext = ""

                if target_ext:
                    # Find matching files (also check xlsx)
                    exts = [target_ext]
                    if target_ext == ".xls":
                        exts = [".xlsx", ".xls"]
                    elif target_ext == ".xml":
                        exts = [".xml"]

                    candidates = [n for n in zf.namelist() if any(n.lower().endswith(ext) for ext in exts)]
                else:
                    candidates = [n for n in zf.namelist() if not n.endswith("/")]

                if not candidates:
                    raise ValueError(f"No matching file found in ZIP: {zf.namelist()}")

                target_name = candidates[0]
                original_filename = target_name

                with zf.open(target_name) as src, dest_path.open("wb") as dst:
                    dst.write(src.read())

                logger.info(f"Extracted {target_name} to {dest_path}")

        finally:
            if zip_path.exists():
                zip_path.unlink()

        return original_filename or str(dest_path.name)
