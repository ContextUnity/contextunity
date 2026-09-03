"""Public redis_register_host seam: concrete bind reuse and bind-all advertisement."""

from __future__ import annotations

import socket
from ipaddress import IPv4Address

import pytest
from contextunity.core.grpc_utils import redis_register_host

pytestmark = pytest.mark.unit


class SocketProbe:
    def __init__(self, *, host: str, connect_fails: bool) -> None:
        self.host = str(IPv4Address(host))
        self.connect_fails = connect_fails

    def __enter__(self) -> SocketProbe:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def connect(self, _address: tuple[object, ...]) -> None:
        if self.connect_fails:
            raise OSError("network unreachable")

    def getsockname(self) -> tuple[str, int]:
        return (self.host, 0)


class TestRedisRegisterHost:
    @pytest.mark.parametrize(
        "bind_host",
        [
            pytest.param("192.168.1.20", id="ipv4"),
            pytest.param("2001:db8::20", id="ipv6"),
            pytest.param("grpc.internal", id="hostname"),
        ],
    )
    def test_concrete_bind_host_is_reused(self, bind_host: str) -> None:
        assert redis_register_host(bind_host) == bind_host

    @pytest.mark.parametrize(
        ("bind_host", "probe_host", "connect_fails", "expected"),
        [
            pytest.param("0.0.0.0", "10.1.2.3", False, "10.1.2.3", id="ipv4-any"),
            pytest.param("::", "10.1.2.3", False, "10.1.2.3", id="ipv6-any-to-ipv4"),
            pytest.param("[::]", "10.1.2.3", False, "10.1.2.3", id="bracketed-ipv6"),
            pytest.param("*", "10.1.2.3", False, "10.1.2.3", id="wildcard"),
            pytest.param("  ", "0.0.0.0", True, "127.0.0.1", id="blank-fallback"),
        ],
    )
    def test_bind_all_never_published(
        self,
        monkeypatch: pytest.MonkeyPatch,
        bind_host: str,
        probe_host: str,
        connect_fails: bool,
        expected: str,
    ) -> None:
        probe = SocketProbe(host=probe_host, connect_fails=connect_fails)

        def socket_factory(family: int, socket_type: int) -> SocketProbe:
            assert family == socket.AF_INET
            assert socket_type == socket.SOCK_DGRAM
            return probe

        monkeypatch.setattr("socket.socket", socket_factory)
        advertised = redis_register_host(bind_host)

        assert advertised == expected
        assert advertised not in {"0.0.0.0", "::", "[::]", "*", ""}
