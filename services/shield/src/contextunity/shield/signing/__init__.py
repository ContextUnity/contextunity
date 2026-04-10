"""contextunity.shield signing backends — Pro security features.

Provides production-grade signing backends:
- Ed25519Backend: Asymmetric signing / verification (supports PEM files and base64 keys)
- KmsBackend: Cloud KMS/HSM (enterprise, kid-based rotation)

Usage:
    from contextunity.shield.signing import Ed25519Backend

    # Signer mode (Shield-side)
    signer = Ed25519Backend(private_key_path="keys/signing.key")

    # Verifier mode from file
    verifier = Ed25519Backend(public_key_path="keys/signing.pub")

    # Verifier mode from base64 (Router interceptor, from Redis)
    verifier = Ed25519Backend(public_key_b64="...", kid="project:session-v1")
"""

from contextunity.core.ed25519 import Ed25519Backend

from .kms import KmsBackend

__all__ = [
    "Ed25519Backend",
    "KmsBackend",
]
