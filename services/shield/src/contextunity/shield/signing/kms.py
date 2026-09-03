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
from importlib import import_module
from typing import Protocol

from contextunity.core import get_contextunit_logger
from contextunity.core.exceptions import ConfigurationError
from contextunity.core.signing import SignedPayload

logger = get_contextunit_logger(__name__)


class _KmsSignResponseLike(Protocol):
    """Represent and manage Kms Sign Response Like logic within the system."""

    signature: bytes


class _KmsPublicKeyResponseLike(Protocol):
    """Represent and manage Kms Public Key Response Like logic within the system."""

    pem: str


class _KmsClientLike(Protocol):
    def asymmetric_sign(self, *, request: object) -> _KmsSignResponseLike:
        """Asymmetric sign.

        Returns:
            _KmsSignResponseLike: An instance of _KmsSignResponseLike.
        """
        ...

    def get_public_key(self, *, request: dict[str, str]) -> _KmsPublicKeyResponseLike:
        """Retrieve the requested public key.

        Returns:
            _KmsPublicKeyResponseLike: An instance of _KmsPublicKeyResponseLike.
        """
        ...


class _KmsModuleLike(Protocol):
    def KeyManagementServiceClient(self) -> _KmsClientLike:
        """Keymanagementserviceclient.

        Returns:
            _KmsClientLike: An instance of _KmsClientLike.
        """
        ...

    def AsymmetricSignRequest(self, *, name: str, data: bytes) -> object:
        """Asymmetricsignrequest.

        Returns:
            object: An instance of object.
        """
        ...


class KmsBackend:
    _key_resource: str
    _kid: str
    _client: _KmsClientLike
    _kms: _KmsModuleLike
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
        """Initialize a new instance of KmsBackend.

        Raises:
            ConfigurationError: If configuration parameters are invalid.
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
        """Algorithm.

        Returns:
            str: The resulting string value.
        """
        return "kms"

    @property
    def active_kid(self) -> str:
        """Active kid.

        Returns:
            str: The resulting string value.
        """
        return self._kid

    def sign(self, payload: bytes) -> SignedPayload:
        """Sign payload using Cloud KMS.

        Args:
            payload (bytes): The payload dictionary to process.

        Returns:
            SignedPayload: An instance of SignedPayload.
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
        """Verify KMS signature using public key from KMS.

        Args:
            token_str (str): The raw string representation of the token.

        Returns:
            bytes | None: An instance of bytes | None.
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
