"""Behavioral tests for security.fetch.fetch_safe_url — SSRF-safe fetching.

SSRF-validation tests need no network: ``validate_safe_url`` runs (and raises)
before HTTPX is touched. Fetch-path tests use deterministic client fakes for
redirect, size, status, and transport branches; one hermetic loopback server
proves the direct-egress path against environment proxy settings.
"""

from __future__ import annotations

import asyncio
import gzip
import http.server
import socket
import threading
from collections.abc import AsyncIterator, Iterator
from typing import TypeAlias

import httpx
import pytest
from contextunity.core.exceptions import ResourceFetchError, SecurityError
from contextunity.core.security import fetch_safe_url, fetch_safe_url_sync

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]

_SocketEndpoint: TypeAlias = tuple[str, int] | tuple[str, int, int, int] | tuple[int, bytes]
_SocketAddressInfo: TypeAlias = tuple[socket.AddressFamily, socket.SocketKind, int, str, _SocketEndpoint]


class TestSsrfValidationBlocks:
    """The SSRF policy is enforced before any socket is opened."""

    @pytest.mark.parametrize(
        "url",
        [
            "http://169.254.169.254/latest/meta-data/",
            "http://localhost/admin",
            "http://kubernetes.default.svc/api",
        ],
        ids=["aws-metadata", "localhost", "k8s"],
    )
    async def test_internal_targets_rejected(self, url: str) -> None:
        """Metadata / loopback / k8s targets raise SecurityError, never fetched."""
        with pytest.raises(SecurityError):
            await fetch_safe_url(url)


class _FakeResponse:
    """Minimal streaming-response stand-in for httpx.Response."""

    def __init__(
        self,
        *,
        status_code: int,
        chunks: list[bytes],
        is_redirect: bool = False,
        headers: dict[str, str] | None = None,
        delay_s: float = 0.0,
    ) -> None:
        self.status_code = status_code
        self.is_redirect = is_redirect
        self._chunks = chunks
        self.headers = headers or {}
        self._delay_s = delay_s

    async def aiter_bytes(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            yield chunk

    async def aiter_raw(self) -> AsyncIterator[bytes]:
        for chunk in self._chunks:
            if self._delay_s:
                await asyncio.sleep(self._delay_s)
            yield chunk

    def iter_bytes(self) -> Iterator[bytes]:
        yield from self._chunks

    def iter_raw(self) -> Iterator[bytes]:
        yield from self._chunks


class _FakeStreamCtx:
    """Context manager returned by either fake client's ``stream(...)``."""

    def __init__(self, response: _FakeResponse | None, error: Exception | None) -> None:
        self._response = response
        self._error = error

    async def __aenter__(self) -> _FakeResponse:
        if self._error is not None:
            raise self._error
        if self._response is None:
            raise AssertionError("fake stream needs a response or an error")
        return self._response

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    def __enter__(self) -> _FakeResponse:
        if self._error is not None:
            raise self._error
        if self._response is None:
            raise AssertionError("fake stream needs a response or an error")
        return self._response

    def __exit__(self, *_exc: object) -> bool:
        return False


class _FakeClient:
    """Dual-protocol client fake for the external ``httpx`` boundary."""

    def __init__(self, response: _FakeResponse | None, error: Exception | None) -> None:
        self._response = response
        self._error = error
        self.requests: list[tuple[object, dict[str, object]]] = []

    async def __aenter__(self) -> _FakeClient:
        return self

    async def __aexit__(self, *_exc: object) -> bool:
        return False

    def __enter__(self) -> _FakeClient:
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False

    def stream(self, _method: str, url: object, **kwargs: object) -> _FakeStreamCtx:
        self.requests.append((url, kwargs))
        return _FakeStreamCtx(self._response, self._error)


def _install_fake_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    response: _FakeResponse | None = None,
    error: Exception | None = None,
    sync: bool = False,
) -> None:
    """Install one fake at the async or sync public ``httpx`` client boundary."""

    def client_factory(**_kwargs: object) -> _FakeClient:
        return _FakeClient(response, error)

    client_name = "Client" if sync else "AsyncClient"
    monkeypatch.setattr(httpx, client_name, client_factory)


def _public_address(host: str, port: int, **_kwargs: object) -> list[_SocketAddressInfo]:
    """Return one public IPv4 answer from the external resolver boundary."""
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]


def _install_recording_client(
    monkeypatch: pytest.MonkeyPatch,
    *,
    sync: bool,
) -> _FakeClient:
    """Install a successful client and return it so public request fields can be checked."""
    client = _FakeClient(_FakeResponse(status_code=200, chunks=[b"ok"]), None)

    def client_factory(**_kwargs: object) -> _FakeClient:
        return client

    monkeypatch.setattr(httpx, "Client" if sync else "AsyncClient", client_factory)
    return client


def _local_http_server() -> tuple[http.server.ThreadingHTTPServer, list[tuple[str, str]]]:
    """Create a loopback server that records the request target and Host header."""
    requests: list[tuple[str, str]] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            requests.append((self.path, self.headers["Host"]))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"direct")

        def log_message(self, format: str, *args: object) -> None:
            return

    return http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler), requests


class TestFetchBehavior:
    """Validated URLs are fetched with bounded redirect / size / status / transport."""

    async def test_successful_fetch_returns_joined_bytes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=200, chunks=[b"hello", b"-world"]))
        data = await fetch_safe_url("https://example.com/file.bin")
        assert data == b"hello-world"

    async def test_redirect_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=302, chunks=[], is_redirect=True))
        with pytest.raises(SecurityError):
            await fetch_safe_url("https://example.com/redirect")

    async def test_oversize_body_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=200, chunks=[b"x" * 1024]))
        with pytest.raises(SecurityError):
            await fetch_safe_url("https://example.com/big", max_bytes=512)

    async def test_error_status_wrapped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=404, chunks=[]))
        with pytest.raises(ResourceFetchError):
            await fetch_safe_url("https://example.com/missing")

    async def test_transport_error_wrapped(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(monkeypatch, error=httpx.ConnectError("boom"))
        with pytest.raises(ResourceFetchError):
            await fetch_safe_url("https://example.com/down")

    async def test_async_fetch_pins_the_first_public_dns_answer(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A later private DNS answer cannot change the selected connection peer."""
        private_answer: _SocketAddressInfo = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        private_answers: list[_SocketAddressInfo] = [private_answer]
        answer_sets: list[list[_SocketAddressInfo]] = [
            _public_address("example.com", 443),
            private_answers,
        ]
        answers: Iterator[list[_SocketAddressInfo]] = iter(answer_sets)
        calls = 0

        def rebinding_resolver(*_args: object, **_kwargs: object) -> list[_SocketAddressInfo]:
            nonlocal calls
            calls += 1
            return next(answers)

        monkeypatch.setattr(socket, "getaddrinfo", rebinding_resolver)
        client = _install_recording_client(monkeypatch, sync=False)

        assert await fetch_safe_url("https://example.com/path", headers={"Host": "attacker"}) == b"ok"
        assert len(client.requests) == 1
        url, kwargs = client.requests[0]
        assert str(url).startswith("https://93.184.216.34/")
        assert kwargs["headers"] == {"Host": "example.com", "Accept-Encoding": "identity"}
        assert kwargs["extensions"] == {"sni_hostname": "example.com"}
        assert calls == 1

    async def test_async_fetch_normalizes_an_idn_host_for_http_and_tls(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """IDN hosts become ASCII Host/SNI values accepted by HTTPX."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        client = _install_recording_client(monkeypatch, sync=False)

        assert await fetch_safe_url("https://tést.example/path") == b"ok"
        _url, kwargs = client.requests[0]
        assert kwargs["headers"] == {"Host": "xn--tst-bma.example", "Accept-Encoding": "identity"}
        assert kwargs["extensions"] == {"sni_hostname": "xn--tst-bma.example"}

    async def test_async_fetch_brackets_an_ipv6_host_without_an_explicit_port(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The HTTP Host grammar requires brackets for a default-port IPv6 literal."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        client = _install_recording_client(monkeypatch, sync=False)

        assert await fetch_safe_url("https://[2606:4700:4700::1111]/path") == b"ok"
        _url, kwargs = client.requests[0]
        assert kwargs["headers"] == {"Host": "[2606:4700:4700::1111]", "Accept-Encoding": "identity"}

    async def test_async_fetch_does_not_open_a_request_when_dns_is_empty(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """An empty resolver answer fails closed before an HTTP client is created."""

        def empty_resolver(*_args: object, **_kwargs: object) -> list[_SocketAddressInfo]:
            return []

        monkeypatch.setattr(socket, "getaddrinfo", empty_resolver)

        def unexpected_client(**_kwargs: object) -> _FakeClient:
            raise AssertionError("HTTP client must not be created")

        monkeypatch.setattr(httpx, "AsyncClient", unexpected_client)
        with pytest.raises(SecurityError, match="no addresses"):
            await fetch_safe_url("https://example.com/path")

    async def test_async_fetch_does_not_open_a_request_when_dns_is_invalid(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A malformed resolver result fails closed before an HTTP client is created."""

        def invalid_resolver(*_args: object, **_kwargs: object) -> list[_SocketAddressInfo]:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("not-an-ip", 443))]

        monkeypatch.setattr(socket, "getaddrinfo", invalid_resolver)

        def unexpected_client(**_kwargs: object) -> _FakeClient:
            raise AssertionError("HTTP client must not be created")

        monkeypatch.setattr(httpx, "AsyncClient", unexpected_client)
        with pytest.raises(SecurityError, match="invalid address"):
            await fetch_safe_url("https://example.com/path")

    async def test_async_fetch_rejects_a_mixed_public_and_private_dns_answer(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """Every DNS answer must be public so address ordering cannot bypass SSRF policy."""
        private_answer: _SocketAddressInfo = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        mixed = _public_address("example.com", 443) + [private_answer]

        def mixed_resolver(*_args: object, **_kwargs: object) -> list[_SocketAddressInfo]:
            return mixed

        monkeypatch.setattr(socket, "getaddrinfo", mixed_resolver)

        with pytest.raises(SecurityError, match="non-public"):
            await fetch_safe_url("https://example.com/path")

    async def test_async_fetch_rejects_encoded_body_before_decompression(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A tiny gzip response cannot expand beyond the raw-body cap."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        _install_fake_client(
            monkeypatch,
            response=_FakeResponse(
                status_code=200,
                chunks=[gzip.compress(b"x" * 4096)],
                headers={"content-encoding": "gzip"},
            ),
        )

        with pytest.raises(SecurityError, match="Content-Encoding"):
            await fetch_safe_url("https://example.com/compressed", max_bytes=32)

    async def test_async_fetch_enforces_a_total_deadline(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Slow chunks cannot extend a fetch indefinitely through per-read timeouts."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        _install_fake_client(
            monkeypatch,
            response=_FakeResponse(status_code=200, chunks=[b"late"], delay_s=0.02),
        )

        with pytest.raises(ResourceFetchError, match="TimeoutError"):
            await fetch_safe_url("https://example.com/slow", timeout_s=0.001)

    async def test_async_fetch_deadline_bounds_a_slow_dns_resolver(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """DNS runs off-loop and cannot postpone the typed async deadline."""
        started = threading.Event()
        release = threading.Event()

        def delayed_resolver(*_args: object, **_kwargs: object) -> list[_SocketAddressInfo]:
            started.set()
            assert release.wait(timeout=1)
            return _public_address("example.com", 443)

        monkeypatch.setattr(socket, "getaddrinfo", delayed_resolver)
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=200, chunks=[b"unreachable"]))
        task = asyncio.create_task(fetch_safe_url("https://example.com/slow-dns", timeout_s=0.01))
        try:
            while not started.is_set():
                await asyncio.sleep(0)
            with pytest.raises(ResourceFetchError, match="TimeoutError"):
                await task
        finally:
            release.set()


class TestSyncFetchBehavior:
    """Sync helper enforces the same bounded fetch behavior."""

    async def test_successful_sync_fetch_returns_joined_bytes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(
            monkeypatch,
            response=_FakeResponse(status_code=200, chunks=[b"<html>", b"</html>"]),
            sync=True,
        )
        data = fetch_safe_url_sync("https://example.com/page", headers={"User-Agent": "test"})
        assert data == b"<html></html>"

    async def test_sync_redirect_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(
            monkeypatch,
            response=_FakeResponse(status_code=302, chunks=[], is_redirect=True),
            sync=True,
        )
        with pytest.raises(SecurityError):
            fetch_safe_url_sync("https://example.com/redirect")

    async def test_sync_oversize_body_rejected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _install_fake_client(
            monkeypatch,
            response=_FakeResponse(status_code=200, chunks=[b"x" * 513]),
            sync=True,
        )
        with pytest.raises(SecurityError):
            fetch_safe_url_sync("https://example.com/big", max_bytes=512)

    async def test_sync_fetch_pins_peer_and_preserves_host_and_sni(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The synchronous path uses the same peer pinning contract."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        client = _install_recording_client(monkeypatch, sync=True)

        assert fetch_safe_url_sync("https://example.com:8443/path", headers={"User-Agent": "test"}) == b"ok"
        url, kwargs = client.requests[0]
        assert str(url).startswith("https://93.184.216.34:8443/")
        assert kwargs["headers"] == {
            "User-Agent": "test",
            "Host": "example.com:8443",
            "Accept-Encoding": "identity",
        }
        assert kwargs["extensions"] == {"sni_hostname": "example.com"}

    async def test_sync_fetch_normalizes_idn_and_brackets_default_port_ipv6(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The synchronous path preserves valid ASCII HTTP header syntax too."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        idn_client = _install_recording_client(monkeypatch, sync=True)

        assert fetch_safe_url_sync("https://tést.example/path") == b"ok"
        _url, kwargs = idn_client.requests[0]
        assert kwargs["headers"] == {"Host": "xn--tst-bma.example", "Accept-Encoding": "identity"}
        assert kwargs["extensions"] == {"sni_hostname": "xn--tst-bma.example"}

        ipv6_client = _install_recording_client(monkeypatch, sync=True)
        assert fetch_safe_url_sync("https://[2606:4700:4700::1111]/path") == b"ok"
        _url, kwargs = ipv6_client.requests[0]
        assert kwargs["headers"] == {"Host": "[2606:4700:4700::1111]", "Accept-Encoding": "identity"}

    async def test_sync_fetch_checks_the_deadline_after_each_raw_chunk(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A read that crosses the deadline fails before its bytes are retained."""
        monkeypatch.setattr(socket, "getaddrinfo", _public_address)
        _install_fake_client(monkeypatch, response=_FakeResponse(status_code=200, chunks=[b"late"]), sync=True)
        monotonic_values = iter([0.0, 0.0, 0.002])
        monkeypatch.setattr("contextunity.core.security.fetch.time.monotonic", lambda: next(monotonic_values, 0.002))

        with pytest.raises(ResourceFetchError, match="TimeoutError"):
            fetch_safe_url_sync("https://example.com/slow", timeout_s=0.001)

    async def test_sync_fetch_bypasses_environment_proxy_with_a_direct_pinned_connection(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """A real loopback peer receives the original Host through direct egress."""
        server, requests = _local_http_server()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        calls = 0
        original_resolver = socket.getaddrinfo

        def local_resolver(
            host: str | bytes | None,
            resolved_port: str | int | None,
            family: int = 0,
            type: int = 0,
            proto: int = 0,
            flags: int = 0,
        ) -> list[_SocketAddressInfo]:
            nonlocal calls
            if host == "example.test":
                assert resolved_port == port
                calls += 1
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]
            return original_resolver(host, resolved_port, family, type, proto, flags)

        monkeypatch.setattr(socket, "getaddrinfo", local_resolver)
        monkeypatch.delenv("NO_PROXY", raising=False)
        monkeypatch.delenv("no_proxy", raising=False)
        monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
        monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
        try:
            with pytest.raises(httpx.ConnectError):
                with httpx.Client(trust_env=True, timeout=0.1) as proxy_client:
                    proxy_client.get(f"http://127.0.0.1:{port}/proxy-control")
            assert fetch_safe_url_sync(f"http://example.test:{port}/pinned", allow_local=True) == b"direct"
        finally:
            server.shutdown()
            thread.join()
            server.server_close()

        assert calls == 1
        assert requests == [("/pinned", f"example.test:{port}")]
