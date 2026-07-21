"""Server-side storage for opaque Forge dashboard sessions."""

from __future__ import annotations

from secrets import token_urlsafe
from threading import RLock
from time import monotonic


class ForgeSessionStore:
    """Keep operator bearers server-side and expose only opaque browser IDs."""

    def __init__(self, *, max_sessions: int = 1024, ttl_seconds: float = 3600.0) -> None:
        if max_sessions < 1 or ttl_seconds <= 0:
            raise ValueError("Forge session limits must be positive")
        self._max_sessions = max_sessions
        self._ttl_seconds = ttl_seconds
        self._sessions: dict[str, tuple[str, float]] = {}
        self._lock = RLock()

    def _purge_expired(self, now: float) -> None:
        expired = [
            session_id for session_id, (_, deadline) in self._sessions.items() if deadline <= now
        ]
        for session_id in expired:
            self._sessions.pop(session_id, None)

    def create(self, bearer: str, *, ttl_seconds: float | None = None) -> str:
        """Store a verified bearer without outliving its own token lifetime."""
        effective_ttl = (
            self._ttl_seconds if ttl_seconds is None else min(self._ttl_seconds, ttl_seconds)
        )
        if effective_ttl <= 0:
            raise ValueError("Cannot create a Forge session for an expired token")
        session_id = token_urlsafe(32)
        with self._lock:
            now = monotonic()
            self._purge_expired(now)
            while len(self._sessions) >= self._max_sessions:
                self._sessions.pop(next(iter(self._sessions)))
            self._sessions[session_id] = (bearer, now + effective_ttl)
        return session_id

    def get(self, session_id: str) -> str | None:
        """Return the server-side bearer for an opaque session ID."""
        with self._lock:
            now = monotonic()
            entry = self._sessions.get(session_id)
            if entry is None:
                return None
            bearer, deadline = entry
            if deadline <= now:
                self._sessions.pop(session_id, None)
                return None
            return bearer

    def revoke(self, session_id: str) -> None:
        """Invalidate an opaque browser session."""
        with self._lock:
            self._sessions.pop(session_id, None)

    def clear(self) -> None:
        """Clear all state; used by process shutdown and isolated tests."""
        with self._lock:
            self._sessions.clear()


_session_store = ForgeSessionStore()


def get_forge_session_store() -> ForgeSessionStore:
    """Return Forge's process-local opaque-session store."""
    return _session_store


def reset_forge_session_store() -> None:
    """Clear all process-local Forge sessions."""
    _session_store.clear()


__all__ = ["ForgeSessionStore", "get_forge_session_store", "reset_forge_session_store"]
