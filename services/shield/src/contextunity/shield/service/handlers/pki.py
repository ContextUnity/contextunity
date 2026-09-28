"""Public Shield PKI gRPC handler composition."""

from __future__ import annotations

from typing import TYPE_CHECKING

from contextunity.core import contextunit_pb2
from contextunity.shield.helpers import ShieldResponseFactory
from contextunity.shield.service.handlers.pki_bootstrap import ShieldServicerContext
from contextunity.shield.service.handlers.pki_policy import get_project_public_key as _get_project_public_key
from contextunity.shield.service.handlers.pki_policy import rotate_project_key as _rotate_project_key
from contextunity.shield.service.handlers.pki_policy import sync_project_policy as _sync_project_policy
from contextunity.shield.service.handlers.pki_session import issue_session_token as _issue_session_token

ContextUnit = contextunit_pb2.ContextUnit

if TYPE_CHECKING:
    from contextunity.shield.db import ShieldDB
    from contextunity.shield.revocation import RevocationStore


class PKIHandler:
    """Handles per-project PKI operations via ShieldDB."""

    _db: ShieldDB
    _respond: ShieldResponseFactory
    _redis_url: str
    _revocation_store: RevocationStore | None

    def __init__(
        self,
        db: ShieldDB,
        make_response: ShieldResponseFactory,
        *,
        redis_url: str = "redis://localhost:6379/0",
    ) -> None:
        """Initialize a new instance of PKIHandler.

        Args:
            db ('ShieldDB'): The database connection or session instance.
            make_response (Callable[[Mapping[str, object]], ContextUnit]): The make response parameter.
            redis_url: Redis URL backing the revoke_token/revoke_all actions
                (lazily connected on first use — see ``_get_revocation_store``).
        """
        self._db = db
        self._respond = make_response
        self._redis_url = redis_url
        self._revocation_store = None

    def _get_revocation_store(self) -> RevocationStore:
        """Lazily construct the Redis-backed RevocationStore."""
        if self._revocation_store is None:
            from contextunity.shield.revocation import RevocationStore

            self._revocation_store = RevocationStore(redis_url=self._redis_url)
        return self._revocation_store

    async def issue_session_token(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Issue a project-bound session token through the issuance owner."""
        return await _issue_session_token(self._db, self._respond, self._get_revocation_store, request, context)

    async def sync_project_policy(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Apply project-admin policy changes through the policy owner."""
        return await _sync_project_policy(self._db, self._respond, self._get_revocation_store, request, context)

    async def get_project_public_key(self, request: ContextUnit, _context: ShieldServicerContext) -> ContextUnit:
        """Return a project's verification key through the key owner."""
        return await _get_project_public_key(self._db, self._respond, request)

    async def rotate_project_key(self, request: ContextUnit, context: ShieldServicerContext) -> ContextUnit:
        """Rotate a project's key through the policy/key owner."""
        return await _rotate_project_key(self._db, self._respond, self._get_revocation_store, request, context)


__all__ = ["PKIHandler"]
