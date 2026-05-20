"""ShieldClient - SDK client for contextunity.shield service."""

from __future__ import annotations

from ._base import BaseServiceClient


class ShieldClient(BaseServiceClient):
    """Client for interacting with contextunity.shield using ContextUnit protocol."""

    _service_name = "shield"
    _default_port = "50054"
    _config_url_attr = "shield_url"
    _stub_class_name = "ShieldServiceStub"

    async def scan(self, *, content: str, categories: list[str] | None = None) -> dict[str, object]:
        """Scan content for compliance violations against Shield policies.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("Scan", {"text": content, "validators": categories or []})

    async def get_secret(self, *, path: str, tenant_id: str = "", version: int | None = None) -> dict[str, object]:
        """Retrieve a secret from the Shield vault.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        payload: dict[str, object] = {"path": path, "tenant_id": tenant_id}
        if version is not None:
            payload["version"] = version
        return await self._call("GetSecret", payload)

    async def put_secret(
        self,
        *,
        path: str,
        value: str,
        tenant_id: str = "",
        tags: dict[str, object] | None = None,
        ttl_seconds: int | None = None,
    ) -> dict[str, object]:
        """Store a secret in the Shield vault.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        payload: dict[str, object] = {
            "path": path,
            "value": value,
            "tenant_id": tenant_id,
            "tags": tags or {},
        }
        if ttl_seconds is not None:
            payload["ttl_seconds"] = ttl_seconds
        return await self._call("PutSecret", payload)

    async def list_secrets(self, *, prefix: str = "", tenant_id: str = "") -> dict[str, object]:
        """List secrets in the Shield vault by prefix.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("ListSecrets", {"prefix": prefix, "tenant_id": tenant_id})

    async def rotate_secret(
        self,
        *,
        path: str,
        new_value: str,
        tenant_id: str = "",
        invalidate_previous: bool = False,
    ) -> dict[str, object]:
        """Rotate an existing secret in the Shield vault.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call(
            "RotateSecret",
            {
                "path": path,
                "new_value": new_value,
                "tenant_id": tenant_id,
                "invalidate_previous": invalidate_previous,
            },
        )

    async def encrypt(
        self, *, data: str, algorithm: str = "aes-256-gcm", key_ref: str = "default"
    ) -> dict[str, object]:
        """Encrypt plaintext data using Shield's KMS.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call(
            "Encrypt",
            {"plaintext": data, "backend": algorithm, "key_ref": key_ref},
        )

    async def decrypt(self, *, ciphertext_b64: str) -> dict[str, object]:
        """Decrypt ciphertext using Shield's KMS.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("Decrypt", {"ciphertext_b64": ciphertext_b64})

    async def issue_session_token(
        self,
        *,
        project_id: str,
        required_services: dict[str, bool] | None = None,
    ) -> dict[str, object]:
        """Request a signed session token for cross-service authentication.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        payload: dict[str, object] = {"project_id": project_id}
        if required_services:
            payload["required_services"] = required_services
        return await self._call("IssueSessionToken", payload)

    async def get_project_public_key(self, *, project_id: str) -> dict[str, object]:
        """Get the public key used by Shield for a given project.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("GetProjectPublicKey", {"project_id": project_id})

    async def rotate_project_key(self, *, project_id: str) -> dict[str, object]:
        """Rotate the cryptographic key pair for a given project.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("RotateProjectKey", {"project_id": project_id})

    async def get_stats(self) -> dict[str, object]:
        """Retrieve runtime metrics and statistics from the Shield service.

        Returns:
            dict[str, object]: A dictionary containing the results.
        """
        return await self._call("GetStats", {})


__all__ = ["ShieldClient"]
