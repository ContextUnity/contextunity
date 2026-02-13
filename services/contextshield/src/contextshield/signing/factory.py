"""Factory for creating signing backends from configuration.

This is the entry point that contextcore.signing.get_signing_backend()
auto-discovers when contextshield is installed.

Usage:
    from contextshield.signing import create_backend
    backend = create_backend(security_config)
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from contextcore.config import SharedSecurityConfig
    from contextcore.signing import SigningBackend

logger = logging.getLogger(__name__)


def create_backend(config: SharedSecurityConfig) -> SigningBackend:
    """Create a SigningBackend from SharedSecurityConfig.

    Args:
        config: Security configuration with signing backend type,
                key paths, and kid.

    Returns:
        Configured SigningBackend instance.

    Raises:
        ValueError: If backend type is unknown.
        ImportError: If required dependencies are missing.
    """
    backend_type = (
        config.signing_backend.value
        if hasattr(config.signing_backend, "value")
        else str(config.signing_backend)
    )

    match backend_type:
        case "ed25519":
            from .ed25519 import Ed25519Backend

            return Ed25519Backend(
                private_key_path=config.private_key_path or None,
                public_key_path=config.public_key_path or None,
                kid=config.signing_key_id,
            )

        case "kms":
            from .kms import KmsBackend

            if not config.kms_key_resource:
                raise ValueError(
                    "KmsBackend requires KMS_KEY_RESOURCE environment variable"
                )
            return KmsBackend(
                key_resource=config.kms_key_resource,
                kid=config.signing_key_id,
            )

        case _:
            raise ValueError(
                f"Unknown signing backend: {backend_type!r}. "
                f"Supported by contextshield: ed25519, kms"
            )


__all__ = ["create_backend"]
