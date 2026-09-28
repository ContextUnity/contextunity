"""Security utilities for ContextUnity.

Provides generic validation functions, such as SSRF-safe URL validation.
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from contextunity.core.exceptions import SecurityError

__all__ = ["validate_safe_url"]


def _validated_url_parts(url: object, allow_local: bool) -> tuple[str, str, int | None]:
    """Return a structurally valid URL, hostname, and optional explicit port.

    The local-target allowlist is checked before DNS resolution so protected
    literal names fail without touching the resolver.
    """

    if not isinstance(url, str) or not url:
        raise SecurityError("URL must be a non-empty string.")

    try:
        parsed = urlparse(url)
    except Exception as e:
        raise SecurityError(f"Failed to parse URL: {e}")

    # 1. Block dangerous schemes immediately
    if parsed.scheme.lower() not in ("http", "https"):
        raise SecurityError(f"Unsafe URL scheme '{parsed.scheme}'. Only http and https are allowed.")

    # 2. Reject protected literal hostnames before invoking the resolver.
    hostname = parsed.hostname
    if not hostname:
        raise SecurityError("URL must include a valid hostname.")

    if not allow_local:
        # Check explicit loopback/metadata hostnames
        forbidden_hosts = {
            "localhost",
            "169.254.169.254",  # AWS/GCP metadata
            "kubernetes.default.svc",
        }
        if hostname.lower() in forbidden_hosts:
            raise SecurityError(f"URL targeting protected/local hostname '{hostname}' is not allowed.")

    try:
        return url, hostname, parsed.port
    except ValueError as exc:
        raise SecurityError("URL must include a valid port.") from exc


def resolve_safe_url(url: object, allow_local: bool = False) -> tuple[str, str, str, str]:
    """Resolve a validated URL once and return its approved connection details.

    Returns the original URL, one numeric peer address, the TLS server name,
    and the HTTP Host header. Every DNS answer must be globally routable unless
    local targets were explicitly allowed.
    """
    safe_url, hostname, explicit_port = _validated_url_parts(url, allow_local)
    try:
        ascii_hostname = hostname.encode("idna").decode("ascii")
    except UnicodeError as exc:
        raise SecurityError("URL hostname could not be normalized.") from exc

    import socket

    port = explicit_port if explicit_port is not None else (443 if urlparse(safe_url).scheme.lower() == "https" else 80)
    try:
        results = socket.getaddrinfo(ascii_hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise SecurityError("URL host could not be resolved.") from exc

    if not results:
        raise SecurityError("URL host resolved to no addresses.")

    addresses: list[str] = []
    try:
        for result in results:
            address = result[4][0]
            if not isinstance(address, str):
                raise ValueError("resolver returned a non-string address")
            ip = ipaddress.ip_address(address)
            if not allow_local and not ip.is_global:
                raise SecurityError(
                    f"URL targeting non-public IP address '{address}' is not allowed.",
                )
            addresses.append(address)
    except (IndexError, TypeError, ValueError) as exc:
        raise SecurityError("URL host resolved to an invalid address.") from exc

    host_header = f"[{ascii_hostname}]" if ":" in ascii_hostname else ascii_hostname
    if explicit_port is not None:
        host_header = f"{host_header}:{explicit_port}"
    return safe_url, addresses[0], ascii_hostname, host_header


def validate_safe_url(url: object, allow_local: bool = False) -> str:
    """Validate a URL to prevent Server-Side Request Forgery (SSRF).

    Enforces scheme (http/https only), rejects file://, ftp://, dict://, etc.
    Optionally permits loopback, link-local, and private addresses.

    Args:
        url: The URL string to validate.
        allow_local: If True, permits local/private resolved addresses.

    Returns:
        The validated URL string if safe.

    Raises:
        SecurityError: If the URL is unsafe, malformed, or cannot resolve.
    """
    safe_url, _peer, _server_name, _host_header = resolve_safe_url(url, allow_local)
    return safe_url
