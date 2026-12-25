"""Real loopback transport seams for public Core gRPC channel factories."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from ipaddress import IPv4Address
from pathlib import Path
from typing import NoReturn, TypedDict

import grpc
import grpc.aio
import pytest
import pytest_asyncio
from contextunity.core import SharedConfig
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.grpc_utils import (
    create_channel,
    create_channel_sync,
    create_server_credentials,
    start_grpc_server,
)
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from tests.integration_inproc.loopback import build_server, open_channel, serve_loopback

_ECHO_METHOD = "/test.Echo/EchoBytes"
_MESSAGE_LIMIT = 50 * 1024 * 1024


class _MtlsPaths(TypedDict):
    ca: str
    server_cert: str
    server_key: str
    client_cert: str
    client_key: str


class _DynamicEchoHandler(grpc.GenericRpcHandler):
    """Generic handler that echoes raw bytes."""

    def service(self, handler_call_details: grpc.HandlerCallDetails) -> grpc.RpcMethodHandler[bytes, bytes] | None:
        if handler_call_details.method != _ECHO_METHOD:
            return None

        async def echo(request: bytes, _context: grpc.aio.ServicerContext[bytes, bytes]) -> bytes:
            return request

        return grpc.unary_unary_rpc_method_handler(
            echo,
            request_deserializer=_identity_bytes,
            response_serializer=_identity_bytes,
        )


def _identity_bytes(value: bytes) -> bytes:
    return value


def _new_private_key() -> RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def _cert_name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def _write_private_key(path: Path, key: RSAPrivateKey) -> None:
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def _write_certificate(path: Path, cert: x509.Certificate) -> None:
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _certificate_builder(
    subject: x509.Name,
    issuer: x509.Name,
    public_key: RSAPublicKey,
) -> x509.CertificateBuilder:
    now = datetime.now(timezone.utc)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(public_key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
    )


def _generate_mtls_files(tmp_path: Path) -> _MtlsPaths:
    ca_key = _new_private_key()
    ca_name = _cert_name("ContextUnity Test CA")
    ca_cert = (
        _certificate_builder(ca_name, ca_name, ca_key.public_key())
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )

    server_key = _new_private_key()
    server_name = _cert_name("localhost")
    server_cert = (
        _certificate_builder(server_name, ca_name, server_key.public_key())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(IPv4Address("127.0.0.1"))]),
            critical=False,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )

    client_key = _new_private_key()
    client_name = _cert_name("contextunity-test-client")
    client_cert = (
        _certificate_builder(client_name, ca_name, client_key.public_key())
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        .sign(private_key=ca_key, algorithm=hashes.SHA256())
    )

    ca_path = tmp_path / "ca.crt"
    server_cert_path = tmp_path / "server.crt"
    server_key_path = tmp_path / "server.key"
    client_cert_path = tmp_path / "client.crt"
    client_key_path = tmp_path / "client.key"
    _write_certificate(ca_path, ca_cert)
    _write_certificate(server_cert_path, server_cert)
    _write_private_key(server_key_path, server_key)
    _write_certificate(client_cert_path, client_cert)
    _write_private_key(client_key_path, client_key)
    return {
        "ca": str(ca_path),
        "server_cert": str(server_cert_path),
        "server_key": str(server_key_path),
        "client_cert": str(client_cert_path),
        "client_key": str(client_key_path),
    }


def _fail_global_core_config() -> NoReturn:
    raise AssertionError("global core config must not be read when explicit config is passed")


def _sync_echo(channel: grpc.Channel, payload: bytes) -> bytes:
    call = channel.unary_unary(
        _ECHO_METHOD,
        request_serializer=_identity_bytes,
        response_deserializer=_identity_bytes,
    )
    return call(payload)


async def _async_echo(
    channel: grpc.aio.Channel,
    payload: bytes,
    *,
    timeout: float | None = None,
) -> bytes:
    call = channel.unary_unary(
        _ECHO_METHOD,
        request_serializer=_identity_bytes,
        response_deserializer=_identity_bytes,
    )
    if timeout is None:
        return await call(payload)
    return await call(payload, timeout=timeout)


def _register_echo(server: grpc.aio.Server) -> None:
    server.add_generic_rpc_handlers((_DynamicEchoHandler(),))


@pytest_asyncio.fixture
async def echo_server(unused_tcp_port: int) -> AsyncIterator[str]:
    options = [
        ("grpc.max_receive_message_length", _MESSAGE_LIMIT),
        ("grpc.max_send_message_length", _MESSAGE_LIMIT),
    ]
    async with serve_loopback(_register_echo, options=options, endpoint=f"127.0.0.1:{unused_tcp_port}") as address:
        yield address


@pytest.mark.asyncio
@pytest.mark.parametrize("use_sync", [False, True], ids=["async", "sync"])
async def test_channel_max_message_length(echo_server: str, use_sync: bool) -> None:
    """Public channel factories apply max-message options on real insecure transport."""
    config = SharedConfig(tls_enabled=False)
    payload = b"x" * (5 * 1024 * 1024)
    oversize = b"x" * (_MESSAGE_LIMIT + 1)
    if use_sync:
        channel = create_channel_sync(echo_server, config=config)
        try:
            assert await asyncio.to_thread(_sync_echo, channel, payload) == payload
            with pytest.raises(grpc.RpcError) as rejected:
                await asyncio.to_thread(_sync_echo, channel, oversize)
            assert rejected.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
        finally:
            channel.close()
        return

    channel = create_channel(echo_server, config=config)
    try:
        assert await _async_echo(channel, payload) == payload
        with pytest.raises(grpc.aio.AioRpcError) as rejected:
            await _async_echo(channel, oversize)
        assert rejected.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
    finally:
        await channel.close()


async def _assert_tls_endpoint_rejects_plaintext_and_wrong_name(endpoint: str, ca_path: str) -> None:
    credentials = grpc.ssl_channel_credentials(Path(ca_path).read_bytes())
    wrong_name = [("grpc.ssl_target_name_override", "wrong.invalid")]
    async with (
        open_channel(endpoint) as plaintext,
        grpc.aio.secure_channel(endpoint, credentials, options=wrong_name) as misnamed,
    ):
        for channel in (plaintext, misnamed):
            with pytest.raises(grpc.aio.AioRpcError) as refused:
                await _async_echo(channel, b"x", timeout=3)
            assert refused.value.code() == grpc.StatusCode.UNAVAILABLE


@pytest.mark.asyncio
async def test_async_channel_mtls_round_trip(
    tmp_path: Path,
    unused_tcp_port: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("contextunity.core.config.get_core_config", _fail_global_core_config)
    paths = _generate_mtls_files(tmp_path)
    config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert=paths["ca"],
        tls_server_cert=paths["server_cert"],
        tls_server_key=paths["server_key"],
        tls_client_cert=paths["client_cert"],
        tls_client_key=paths["client_key"],
        tls_require_client_auth=True,
    )
    credentials = create_server_credentials(config)
    assert credentials is not None
    endpoint = f"127.0.0.1:{unused_tcp_port}"
    async with serve_loopback(_register_echo, credentials=credentials, endpoint=endpoint):
        channel = create_channel(endpoint, config=config)
        try:
            assert await _async_echo(channel, b"mtls-ok", timeout=3) == b"mtls-ok"
        finally:
            await channel.close()


@pytest.mark.asyncio
async def test_sync_channel_allows_server_only_tls_when_client_auth_disabled(
    tmp_path: Path,
    unused_tcp_port: int,
) -> None:
    paths = _generate_mtls_files(tmp_path)
    server_config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert=paths["ca"],
        tls_server_cert=paths["server_cert"],
        tls_server_key=paths["server_key"],
        tls_require_client_auth=False,
    )
    client_config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert=paths["ca"],
        tls_require_client_auth=False,
    )
    credentials = create_server_credentials(server_config)
    assert credentials is not None
    endpoint = f"127.0.0.1:{unused_tcp_port}"
    async with serve_loopback(_register_echo, credentials=credentials, endpoint=endpoint):
        channel = create_channel_sync(endpoint, config=client_config)
        try:
            assert await asyncio.to_thread(_sync_echo, channel, b"server-only") == b"server-only"
        finally:
            channel.close()
        await _assert_tls_endpoint_rejects_plaintext_and_wrong_name(endpoint, paths["ca"])


@pytest.mark.asyncio
async def test_mesh_tls_startup_validator_requires_client_credentials() -> None:
    """Public startup rejects incomplete mesh mTLS before binding the real server."""
    config = SharedConfig(
        tls_enabled=True,
        tls_ca_cert="/service/ca.crt",
        tls_server_cert="/service/server.crt",
        tls_server_key="/service/server.key",
        tls_require_client_auth=True,
    )
    server = build_server()
    try:
        with pytest.raises(ConfigurationError, match="GRPC_TLS_CLIENT_CERT"):
            await start_grpc_server(server, "shield", 0, config=config)
    finally:
        await server.stop(grace=0)


pytestmark = [pytest.mark.integration, pytest.mark.inproc]
