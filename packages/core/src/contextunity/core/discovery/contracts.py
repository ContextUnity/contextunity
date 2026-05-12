"""Discovery storage contracts."""

from __future__ import annotations

from abc import ABC, abstractmethod

from .types import ProjectKeyInfo


class ProjectStore(ABC):
    """Storage boundary for project ownership and key material."""

    @abstractmethod
    def register(
        self,
        project_id: str,
        owner_tenant: str,
        *,
        tools: list[str] | None = None,
        project_secret: str | None = None,
        public_key_b64: str | None = None,
        public_key_kid: str | None = None,
        api_keys: dict[str, str] | None = None,
    ) -> bool:
        """Register or update a project record."""

    @abstractmethod
    def verify_owner(self, project_id: str, claimed_tenant: str) -> bool:
        """Return whether ``claimed_tenant`` may own ``project_id``."""

    @abstractmethod
    def list_projects(self) -> list[dict[str, object]]:
        """Return registered projects for admin/introspection use."""

    @abstractmethod
    def update_public_key(self, project_id: str, public_key_b64: str, public_key_kid: str) -> bool:
        """Update cached public key material."""

    @abstractmethod
    def update_stream_secret(self, project_id: str, stream_secret: str) -> bool:
        """Update cached stream secret material."""

    @abstractmethod
    def get_stream_secret(self, project_id: str) -> str | None:
        """Return cached stream secret if present and valid."""

    @abstractmethod
    def get_key_material(self, project_id: str) -> ProjectKeyInfo | None:
        """Return decrypted project key material if present."""
