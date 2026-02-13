"""ContextShield signing backends — Pro security features.

Provides production-grade signing backends:
- Ed25519Backend: Asymmetric signing (zero-knowledge verification)
- KmsBackend: Cloud KMS/HSM (enterprise, kid-based rotation)

Usage:
    from contextshield.signing import create_backend
    from contextcore.config import SharedSecurityConfig

    config = SharedSecurityConfig(enabled=True, signing_backend="ed25519")
    backend = create_backend(config)
    signed = backend.sign(payload)
"""

from .ed25519 import Ed25519Backend
from .factory import create_backend
from .kms import KmsBackend

__all__ = [
    "Ed25519Backend",
    "KmsBackend",
    "create_backend",
]
