"""Wire-format tests for KmsBackend.verify without a cloud KMS dependency.

Pins the strict 3-part token contract (kid.payload.sig): a kid-less 2-part
token must be rejected before any KMS call, matching Ed25519Backend.
"""

from __future__ import annotations

import base64
import sys

import pytest
from contextunity.shield.signing.kms import KmsBackend
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

_KEY_RESOURCE = "projects/p/locations/global/keyRings/kr/cryptoKeys/k/cryptoKeyVersions/1"
_ACTIVE_KID = "kms-active-key"


class _FakeKmsSignResponse:
    def __init__(self, signature: bytes) -> None:
        self.signature = signature


class _FakeKmsPublicKeyResponse:
    def __init__(self, pem: str) -> None:
        self.pem = pem


class _FormatProbeClient:
    def __init__(self) -> None:
        self._private_key = ec.generate_private_key(ec.SECP256R1())
        self._public_key_pem = (
            self._private_key.public_key()
            .public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )
        self.public_key_lookups = 0

    def asymmetric_sign(self, *, request: dict[str, object]) -> _FakeKmsSignResponse:
        data = request["data"]
        if not isinstance(data, bytes):
            raise TypeError("KMS sign request must contain bytes data")
        return _FakeKmsSignResponse(self._private_key.sign(data, ec.ECDSA(hashes.SHA256())))

    def get_public_key(self, *, request: dict[str, str]) -> _FakeKmsPublicKeyResponse:
        self.public_key_lookups += 1
        return _FakeKmsPublicKeyResponse(self._public_key_pem)


class _FormatProbeKmsModule:
    def __init__(self, client: _FormatProbeClient) -> None:
        self._client = client

    def KeyManagementServiceClient(self) -> _FormatProbeClient:
        return self._client

    def AsymmetricSignRequest(self, **kwargs: object) -> dict[str, object]:
        return dict(kwargs)


def _format_probe_backend(
    monkeypatch: pytest.MonkeyPatch,
    *,
    kid: str = _ACTIVE_KID,
) -> tuple[KmsBackend, _FormatProbeClient]:
    """Construct KmsBackend with a fake KMS client."""
    client = _FormatProbeClient()
    monkeypatch.setitem(sys.modules, "google.cloud.kms", _FormatProbeKmsModule(client))
    return KmsBackend(key_resource=_KEY_RESOURCE, kid=kid), client


def test_verify_rejects_two_part_token(monkeypatch: pytest.MonkeyPatch) -> None:
    payload_b64 = base64.b64encode(b'{"sub":"x"}').decode()
    sig_b64 = base64.b64encode(b"sig").decode()
    backend, client = _format_probe_backend(monkeypatch)
    assert backend.verify(f"{payload_b64}.{sig_b64}") is None
    assert client.public_key_lookups == 0


def test_verify_rejects_single_part_token(monkeypatch: pytest.MonkeyPatch) -> None:
    backend, client = _format_probe_backend(monkeypatch)
    assert backend.verify("just-a-blob") is None
    assert client.public_key_lookups == 0


def test_verify_rejects_empty_token(monkeypatch: pytest.MonkeyPatch) -> None:
    for token in ("", "   "):
        backend, client = _format_probe_backend(monkeypatch)
        assert backend.verify(token) is None
        assert client.public_key_lookups == 0


def test_verify_rejects_empty_signature_part(monkeypatch: pytest.MonkeyPatch) -> None:
    payload_b64 = base64.b64encode(b'{"sub":"x"}').decode()
    backend, client = _format_probe_backend(monkeypatch)
    assert backend.verify(f"kid.{payload_b64}.") is None
    assert client.public_key_lookups == 0


def test_verify_rejects_valid_signature_with_non_active_kid(monkeypatch: pytest.MonkeyPatch) -> None:
    backend, _ = _format_probe_backend(monkeypatch)
    payload = b'{"sub":"x"}'
    signed = backend.sign(payload)
    valid_token = f"{signed.kid}.{signed.payload}.{signed.signature}"

    assert backend.verify(valid_token) == payload

    tampered_kid_token = valid_token.replace(f"{backend.active_kid}.", "rotated-kid.", 1)
    assert backend.verify(tampered_kid_token) is None
