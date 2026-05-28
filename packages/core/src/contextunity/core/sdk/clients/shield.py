"""ShieldClient - SDK client for contextunity.shield service."""

from __future__ import annotations

from contextunity.core.sdk.responses import (
    DecryptResult,
    EncryptResult,
    ListSecretsResult,
    PublicKeyResult,
    PutSecretResult,
    RotateKeyResult,
    RotateSecretResult,
    ScanResult,
    SecretResult,
    SessionTokenResult,
    ShieldStatsResult,
)

from ._base import BaseServiceClient


class ShieldClient(BaseServiceClient):
    """Client for interacting with contextunity.shield using ContextUnit protocol."""

    _service_name = "shield"
    _default_port = "50054"
    _config_url_attr = "shield_url"
    _stub_class_name = "ShieldServiceStub"

    async def scan(self, *, content: str, categories: list[str] | None = None) -> ScanResult:
        """Scan content for compliance violations against Shield policies.

        Args:
            content: Text content to scan.
            categories: Optional list of policy categories to check.

        Returns:
            Scan result with passed status and violations list.
        """
        res = await self._call("Scan", {"text": content, "validators": categories or []})
        return ScanResult(**res)

    async def get_secret(self, *, path: str, tenant_id: str = "", version: int | None = None) -> SecretResult:
        """Retrieve a secret from the Shield vault.

        Args:
            path: Secret path in the vault.
            tenant_id: Tenant identifier for isolation.
            version: Optional specific version to retrieve.

        Returns:
            Secret value with metadata.
        """
        payload: dict[str, object] = {"path": path, "tenant_id": tenant_id}
        if version is not None:
            payload["version"] = version
        res = await self._call("GetSecret", payload)
        return SecretResult(**res)

    async def put_secret(
        self,
        *,
        path: str,
        value: str,
        tenant_id: str = "",
        tags: dict[str, object] | None = None,
        ttl_seconds: int | None = None,
    ) -> PutSecretResult:
        """Store a secret in the Shield vault.

        Args:
            path: Secret path in the vault.
            value: Secret value to store.
            tenant_id: Tenant identifier for isolation.
            tags: Optional key-value tags.
            ttl_seconds: Optional time-to-live in seconds.

        Returns:
            Stored secret path and version.
        """
        payload: dict[str, object] = {
            "path": path,
            "value": value,
            "tenant_id": tenant_id,
            "tags": tags or {},
        }
        if ttl_seconds is not None:
            payload["ttl_seconds"] = ttl_seconds
        res = await self._call("PutSecret", payload)
        return PutSecretResult(**res)

    async def list_secrets(self, *, prefix: str = "", tenant_id: str = "") -> ListSecretsResult:
        """List secrets in the Shield vault by prefix.

        Args:
            prefix: Path prefix to filter.
            tenant_id: Tenant identifier for isolation.

        Returns:
            List of secret metadata entries.
        """
        res = await self._call("ListSecrets", {"prefix": prefix, "tenant_id": tenant_id})
        return ListSecretsResult(**res)

    async def rotate_secret(
        self,
        *,
        path: str,
        new_value: str,
        tenant_id: str = "",
        invalidate_previous: bool = False,
    ) -> RotateSecretResult:
        """Rotate an existing secret in the Shield vault.

        Args:
            path: Secret path in the vault.
            new_value: New secret value.
            tenant_id: Tenant identifier for isolation.
            invalidate_previous: Whether to invalidate the old version.

        Returns:
            Rotated secret path and new version.
        """
        res = await self._call(
            "RotateSecret",
            {
                "path": path,
                "new_value": new_value,
                "tenant_id": tenant_id,
                "invalidate_previous": invalidate_previous,
            },
        )
        return RotateSecretResult(**res)

    async def encrypt(self, *, data: str, algorithm: str = "aes-256-gcm", key_ref: str = "default") -> EncryptResult:
        """Encrypt plaintext data using Shield's KMS.

        Args:
            data: Plaintext to encrypt.
            algorithm: Encryption algorithm.
            key_ref: Key reference identifier.

        Returns:
            Base64-encoded ciphertext.
        """
        res = await self._call(
            "Encrypt",
            {"plaintext": data, "backend": algorithm, "key_ref": key_ref},
        )
        return EncryptResult(**res)

    async def decrypt(self, *, ciphertext_b64: str) -> DecryptResult:
        """Decrypt ciphertext using Shield's KMS.

        Args:
            ciphertext_b64: Base64-encoded ciphertext.

        Returns:
            Decrypted plaintext.
        """
        res = await self._call("Decrypt", {"ciphertext_b64": ciphertext_b64})
        return DecryptResult(**res)

    async def issue_session_token(
        self,
        *,
        project_id: str,
        required_services: dict[str, bool] | None = None,
    ) -> SessionTokenResult:
        """Request a signed session token for cross-service authentication.

        Args:
            project_id: Project identifier.
            required_services: Optional map of required service flags.

        Returns:
            Signed session token and project ID.
        """
        payload: dict[str, object] = {"project_id": project_id}
        if required_services:
            payload["required_services"] = required_services
        res = await self._call("IssueSessionToken", payload)
        return SessionTokenResult(**res)

    async def get_project_public_key(self, *, project_id: str) -> PublicKeyResult:
        """Get the public key used by Shield for a given project.

        Args:
            project_id: Project identifier.

        Returns:
            Public key and algorithm.
        """
        res = await self._call("GetProjectPublicKey", {"project_id": project_id})
        return PublicKeyResult(**res)

    async def rotate_project_key(self, *, project_id: str) -> RotateKeyResult:
        """Rotate the cryptographic key pair for a given project.

        Args:
            project_id: Project identifier.

        Returns:
            New public key.
        """
        res = await self._call("RotateProjectKey", {"project_id": project_id})
        return RotateKeyResult(**res)

    async def get_stats(self) -> ShieldStatsResult:
        """Retrieve runtime metrics and statistics from the Shield service.

        Returns:
            Service statistics including counts and uptime.
        """
        res = await self._call("GetStats", {})
        return ShieldStatsResult(**res)


__all__ = ["ShieldClient"]
