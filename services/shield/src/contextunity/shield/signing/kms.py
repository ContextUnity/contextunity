"""Google Cloud KMS signing backend.

Uses the Google Cloud KMS client for asymmetric signing. Private key material
stays in the configured KMS key version; hardware protection depends on that
key's provider configuration.

Wire format: kid.payload_b64.signature_b64 (3 parts, same as Ed25519)

Key rotation is managed by the cloud provider. The `kid` field
identifies which key version was used for signing.

Dependency: google-cloud-kms (optional, loaded at runtime).
"""

from __future__ import annotations

import base64
from importlib import import_module
from typing import Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.signing import SignedPayload

logger = get_contextunit_logger(__name__)


class _KmsSignResponseLike(Protocol):
    """KMS signing response exposing signature bytes."""

    signature: bytes


class _KmsPublicKeyResponseLike(Protocol):
    """KMS public-key response exposing PEM text."""

    pem: str


class _KmsClientLike(Protocol):
    """Google KMS client methods used for signing and verification."""

    def asymmetric_sign(self, *, request: object) -> _KmsSignResponseLike:
        """Ask KMS to sign the request's payload bytes.

        Args:
            request: Google KMS asymmetric-sign request object.

        Returns:
            Response containing signature bytes.
        """
        ...

    def get_public_key(self, *, request: dict[str, str]) -> _KmsPublicKeyResponseLike:
        """Retrieve PEM for the requested key version.

        Args:
            request: Mapping with the KMS resource ``name``.

        Returns:
            Response containing public-key PEM.
        """
        ...


class _KmsModuleLike(Protocol):
    """Google KMS constructors loaded at runtime."""

    def KeyManagementServiceClient(self) -> _KmsClientLike:
        """Construct a KMS service client.

        Returns:
            Client implementing the signing and public-key methods.
        """
        ...

    def AsymmetricSignRequest(self, *, name: str, data: bytes) -> object:
        """Construct a request to sign payload bytes with a key version.

        Args:
            name: KMS crypto-key-version resource path.
            data: Payload bytes to sign.

        Returns:
            KMS request object accepted by ``asymmetric_sign``.
        """
        ...


class KmsBackend:
    """Google Cloud KMS signing and public-key verification backend.

    Signing delegates to the configured KMS key version. Verification retrieves
    its public key and accepts an EC key with ECDSA/SHA-256 signatures.

    Args:
        key_resource: Cloud KMS key resource path.
            Google: projects/{p}/locations/{l}/keyRings/{kr}/cryptoKeys/{k}/cryptoKeyVersions/{v}
        kid: Key identifier for wire format.
    """

    _key_resource: str
    _kid: str
    _client: _KmsClientLike
    _kms: _KmsModuleLike

    def __init__(
        self,
        *,
        key_resource: str,
        kid: str = "kms-001",
    ) -> None:
        """Load the Google Cloud KMS client for a configured key version.

        Args:
            key_resource: KMS crypto key version resource used for signing.
            kid: Key identifier embedded in signed token wire format.

        Raises:
            ConfigurationError: If the Google KMS package or required client
                APIs are unavailable.
        """
        self._key_resource = key_resource
        self._kid = kid

        try:
            kms_module_obj: object = import_module("google.cloud.kms")
            client_ctor = getattr(kms_module_obj, "KeyManagementServiceClient", None)
            sign_request_ctor = getattr(kms_module_obj, "AsymmetricSignRequest", None)
            if not callable(client_ctor) or not callable(sign_request_ctor):
                raise ConfigurationError("google.cloud.kms is missing required KMS client APIs")

            class _KmsClientAdapter:
                _client: object

                def __init__(self, client: object) -> None:
                    self._client = client

                def asymmetric_sign(self, *, request: object) -> _KmsSignResponseLike:
                    sign = getattr(self._client, "asymmetric_sign", None)
                    if not callable(sign):
                        raise ConfigurationError("KMS client is missing asymmetric_sign")
                    response_obj: object = sign(request=request)
                    signature_obj = getattr(response_obj, "signature", None)
                    if not isinstance(signature_obj, bytes):
                        raise ConfigurationError("KMS sign response missing signature bytes")

                    class _Response:
                        signature: bytes = signature_obj

                    return _Response()

                def get_public_key(self, *, request: dict[str, str]) -> _KmsPublicKeyResponseLike:
                    getter = getattr(self._client, "get_public_key", None)
                    if not callable(getter):
                        raise ConfigurationError("KMS client is missing get_public_key")
                    response_obj: object = getter(request=request)
                    pem_obj = getattr(response_obj, "pem", None)
                    if not isinstance(pem_obj, str):
                        raise ConfigurationError("KMS public key response missing pem")

                    class _PublicKeyResponse:
                        pem: str = pem_obj

                    return _PublicKeyResponse()

            class _KmsModuleAdapter:
                def KeyManagementServiceClient(self) -> _KmsClientLike:
                    return _KmsClientAdapter(client_ctor())

                def AsymmetricSignRequest(self, *, name: str, data: bytes) -> object:
                    return sign_request_ctor(name=name, data=data)

            kms_module: _KmsModuleLike = _KmsModuleAdapter()
            self._kms = kms_module
            self._client = kms_module.KeyManagementServiceClient()
            logger.info("KmsBackend: initialized with key=%s, kid=%s", key_resource, kid)
        except ImportError:
            raise ConfigurationError("KmsBackend requires google-cloud-kms. Install with: pip install google-cloud-kms")

    @property
    def algorithm(self) -> str:
        """Identify this signing backend as KMS.

        Returns:
            str: Always ``kms``.
        """
        return "kms"

    @property
    def active_kid(self) -> str:
        """Return the configured active key identifier.

        Returns:
            str: Key identifier supplied when this backend was created.
        """
        return self._kid

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign the base64 payload bytes with the configured KMS key.

        Args:
            payload: Raw bytes to encode and sign.

        Returns:
            Encoded payload, signature, key identifier, and algorithm label.
        """
        payload_b64 = base64.b64encode(payload).decode()

        # Create the sign request
        sign_request = self._kms.AsymmetricSignRequest(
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
        """Verify a three-part token using the KMS public EC key.

        Args:
            token_str: ``kid.payload.signature`` token to check.

        Returns:
            Decoded payload bytes if the key ID and ECDSA/SHA-256 signature
            match; otherwise None.
        """
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey

        if not token_str or not token_str.strip():
            return None

        # Strict 3-part wire format (kid.payload.sig), matching Ed25519Backend.
        # A kid-less token must never verify — it would bypass key-rotation tracking.
        parts = token_str.strip().rsplit(".", 2)
        if len(parts) != 3:
            return None
        kid, payload_b64, sig_b64 = parts

        if kid != self._kid:
            return None

        if not sig_b64:
            return None

        try:
            # Get public key from KMS (should be cached in production)
            public_key_response = self._client.get_public_key(request={"name": self._key_resource})
            public_key = serialization.load_pem_public_key(public_key_response.pem.encode())
            if not isinstance(public_key, EllipticCurvePublicKey):
                logger.warning("KmsBackend: unsupported public key type for verification")
                return None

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
