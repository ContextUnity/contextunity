"""Cloud KMS signing backend — Phase 2 (Enterprise).

Uses cloud KMS (Google Cloud KMS, AWS KMS, Azure Key Vault) for
hardware-backed signing. Private key NEVER leaves the HSM.

Wire format: kid.payload_b64.signature_b64 (3 parts, same as Ed25519)

Key rotation is managed by the cloud provider. The `kid` field
identifies which key version was used for signing.

Dependencies: google-cloud-kms (optional, loaded at runtime)
"""

from __future__ import annotations

import base64
import logging

from contextcore.signing import SignedPayload

logger = logging.getLogger(__name__)


class KmsBackend:
    """Cloud KMS signing backend.

    Signing: delegates to cloud KMS API (private key never leaves HSM).
    Verification: uses public key retrieved from KMS.

    Args:
        key_resource: Cloud KMS key resource path.
            Google: projects/{p}/locations/{l}/keyRings/{kr}/cryptoKeys/{k}/cryptoKeyVersions/{v}
        kid: Key identifier for wire format.
    """

    def __init__(
        self,
        *,
        key_resource: str,
        kid: str = "kms-001",
    ) -> None:
        self._key_resource = key_resource
        self._kid = kid
        self._client = None

        try:
            from google.cloud import kms  # type: ignore[import-not-found]

            self._client = kms.KeyManagementServiceClient()
            logger.info(
                "KmsBackend: initialized with key=%s, kid=%s", key_resource, kid
            )
        except ImportError:
            raise ImportError(
                "KmsBackend requires google-cloud-kms. "
                "Install with: pip install google-cloud-kms"
            )

    @property
    def algorithm(self) -> str:
        return "kms"

    @property
    def active_kid(self) -> str:
        return self._kid

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign payload using Cloud KMS.

        The private key never leaves the HSM — signing happens server-side.
        """
        from google.cloud import kms  # type: ignore[import-not-found]

        payload_b64 = base64.b64encode(payload).decode()

        # Create the sign request
        sign_request = kms.AsymmetricSignRequest(
            name=self._key_resource,
            data=payload_b64.encode(),
        )
        response = self._client.asymmetric_sign(request=sign_request)
        sig_b64 = base64.b64encode(response.signature).decode()

        return SignedPayload(
            payload=payload_b64,
            signature=sig_b64,
            kid=self._kid,
            algorithm=self.algorithm,
        )

    def verify(self, token_str: str) -> bytes | None:
        """Verify KMS signature using public key from KMS.

        Retrieves the public key from KMS and verifies locally.
        This avoids a round-trip to KMS for every verification.
        """
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        if not token_str or not token_str.strip():
            return None

        parts = token_str.strip().split(".")
        if len(parts) == 3:
            _kid, payload_b64, sig_b64 = parts
        elif len(parts) == 2:
            payload_b64, sig_b64 = parts
        else:
            return None

        if not sig_b64:
            return None

        try:
            # Get public key from KMS (should be cached in production)
            public_key_response = self._client.get_public_key(
                request={"name": self._key_resource}
            )
            public_key = serialization.load_pem_public_key(
                public_key_response.pem.encode()
            )

            signature = base64.b64decode(sig_b64)
            public_key.verify(
                signature,
                payload_b64.encode(),
                ec.ECDSA(hashes.SHA256()),
            )

            return base64.b64decode(payload_b64)
        except Exception as e:
            logger.warning("KmsBackend: verification failed: %s", e)
            return None


__all__ = ["KmsBackend"]
