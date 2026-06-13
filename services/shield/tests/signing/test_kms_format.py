"""Wire-format tests for KmsBackend.verify — no KMS client required.

Pins the strict 3-part token contract (kid.payload.sig): a kid-less 2-part
token must be rejected before any KMS call, matching Ed25519Backend.
"""

import base64

from contextunity.shield.signing.kms import KmsBackend


def _bare_backend() -> KmsBackend:
    """Instance without __init__ — format rejection happens before client use."""
    backend = object.__new__(KmsBackend)
    return backend


def test_verify_rejects_two_part_token() -> None:
    payload_b64 = base64.b64encode(b'{"sub":"x"}').decode()
    sig_b64 = base64.b64encode(b"sig").decode()
    assert _bare_backend().verify(f"{payload_b64}.{sig_b64}") is None


def test_verify_rejects_single_part_token() -> None:
    assert _bare_backend().verify("just-a-blob") is None


def test_verify_rejects_empty_token() -> None:
    assert _bare_backend().verify("") is None
    assert _bare_backend().verify("   ") is None


def test_verify_rejects_empty_signature_part() -> None:
    payload_b64 = base64.b64encode(b'{"sub":"x"}').decode()
    assert _bare_backend().verify(f"kid.{payload_b64}.") is None
