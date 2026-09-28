"""Behavioral tests for security.utils.validate_safe_url — SSRF prevention."""

from __future__ import annotations

import socket
from typing import TypeAlias

import pytest
from contextunity.core.exceptions import SecurityError
from contextunity.core.security.utils import validate_safe_url

pytestmark = pytest.mark.unit

_SocketEndpoint: TypeAlias = tuple[str, int] | tuple[str, int, int, int] | tuple[int, bytes]
_SocketAddressInfo: TypeAlias = tuple[socket.AddressFamily, socket.SocketKind, int, str, _SocketEndpoint]


def _public_resolver(_host: object, port: int, **_kwargs: object) -> list[_SocketAddressInfo]:
    """Return a stable public answer for structural URL-validation tests."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def _loopback_resolver(_host: object, port: int, **_kwargs: object) -> list[_SocketAddressInfo]:
    """Return one loopback address for the explicit allow-local contract."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]


def _metadata_resolver(_host: object, port: int, **_kwargs: object) -> list[_SocketAddressInfo]:
    """Return the metadata address for the explicit allow-local contract."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", port))]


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
    def test_valid_https_urls_pass(self, url: str, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _public_resolver)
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
    def test_localhost_allowed_when_permitted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _loopback_resolver)
        result = validate_safe_url("http://localhost:8080/api", allow_local=True)
        assert result == "http://localhost:8080/api"

    def test_metadata_allowed_when_permitted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _metadata_resolver)
        result = validate_safe_url("http://169.254.169.254/meta", allow_local=True)
        assert result == "http://169.254.169.254/meta"
