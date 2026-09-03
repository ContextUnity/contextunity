"""Behavioral tests for security.utils.validate_safe_url — SSRF prevention."""

from __future__ import annotations

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.security.utils import validate_safe_url

pytestmark = pytest.mark.unit


class TestValidateSafeUrlAccepts:
    @pytest.mark.parametrize(
        "url",
        [
            "https://api.example.com/data",
            "http://example.org:8080/path?q=1",
            "https://sub.domain.co.uk/",
        ],
        ids=["https-standard", "http-with-port", "https-subdomain"],
    )
    def test_valid_https_urls_pass(self, url: str) -> None:
        result = validate_safe_url(url)
        assert result == url


class TestValidateSafeUrlRejects:
    @pytest.mark.parametrize(
        "url",
        ["", None, 42],
        ids=["empty-string", "none", "non-string"],
    )
    def test_empty_or_non_string_rejected(self, url: object) -> None:
        with pytest.raises(SecurityError):
            validate_safe_url(url)

    @pytest.mark.parametrize(
        "url",
        [
            "ftp://evil.com/data",
            "file:///etc/passwd",
            "dict://attacker.com",
            "gopher://internal",
        ],
        ids=["ftp", "file", "dict", "gopher"],
    )
    def test_dangerous_schemes_rejected(self, url: str) -> None:
        with pytest.raises(SecurityError):
            validate_safe_url(url)

    @pytest.mark.parametrize(
        "url",
        [
            "http://localhost/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://kubernetes.default.svc/api",
        ],
        ids=["localhost", "aws-metadata", "k8s"],
    )
    def test_localhost_blocked_by_default(self, url: str) -> None:
        with pytest.raises(SecurityError):
            validate_safe_url(url)

    def test_no_hostname_rejected(self) -> None:
        with pytest.raises(SecurityError):
            validate_safe_url("http:///path-only")


class TestValidateSafeUrlAllowLocal:
    def test_localhost_allowed_when_permitted(self) -> None:
        result = validate_safe_url("http://localhost:8080/api", allow_local=True)
        assert result == "http://localhost:8080/api"

    def test_metadata_allowed_when_permitted(self) -> None:
        result = validate_safe_url("http://169.254.169.254/meta", allow_local=True)
        assert result == "http://169.254.169.254/meta"
