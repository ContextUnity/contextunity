"""Token identity primitives: signed token kind, UUIDv4 IDs, and the legacy-ID policy.

Stdlib-only leaf module; ``contextunity.core.tokens`` re-exports these names.
"""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Final, TypeGuard
from uuid import uuid4


class TokenKind(StrEnum):
    """Closed set of signed token kinds."""

    ROOT = "root"
    SESSION = "session"
    SERVICE = "service"


# Code-owned migration window for signed tokens issued without ``token_kind``.
# Never configurable by operators or environment.
LEGACY_TOKEN_ID_COMPAT_ENABLED: Final[bool] = True

_CANONICAL_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_LEGACY_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:@/-]{0,127}")
_LEGACY_SESSION_ID_RE = re.compile(r"session:([a-z0-9][a-z0-9_\-]{0,62}):\d+")


def new_token_id() -> str:
    """Return a new canonical lowercase hyphenated UUIDv4 token ID."""
    return str(uuid4())


def is_canonical_token_id(value: object) -> TypeGuard[str]:
    """Return whether ``value`` is a canonical lowercase hyphenated RFC 4122 UUIDv4."""
    return isinstance(value, str) and _CANONICAL_ID_RE.fullmatch(value) is not None


def validate_canonical_token_id(value: str) -> str:
    """Return ``value``, raising ``ValueError`` unless it is a canonical UUIDv4."""
    if not is_canonical_token_id(value):
        raise ValueError("Token id must be a canonical lowercase UUIDv4")
    return value


def is_admitted_legacy_token_id(value: object) -> TypeGuard[str]:
    """Return whether ``value`` fits the bounded legacy ID grammar.

    The grammar is 1-128 ASCII characters starting with a letter or digit.
    """
    return isinstance(value, str) and _LEGACY_ID_RE.fullmatch(value) is not None


def validate_wire_token_id(token_id: str, *, token_kind: TokenKind | None) -> str:
    """Return a decoded payload's ``token_id`` unchanged when the ID policy admits it.

    A signed ``token_kind`` requires a canonical UUIDv4. Without a kind, legacy
    IDs are admitted only while ``LEGACY_TOKEN_ID_COMPAT_ENABLED`` is true.

    Raises:
        ValueError: The ID is not admitted.
    """
    if token_kind is None and LEGACY_TOKEN_ID_COMPAT_ENABLED and is_admitted_legacy_token_id(token_id):
        return token_id
    return validate_canonical_token_id(token_id)


def parse_legacy_session_project_id(token_id: str | None) -> str | None:
    """Return the project ID inside a ``session:{project}:{timestamp}`` ID, else ``None``."""
    match = _LEGACY_SESSION_ID_RE.fullmatch(token_id or "")
    return match.group(1) if match else None


def is_session_token(token_id: str, token_kind: TokenKind | None) -> bool:
    """Return whether verified claims identify a session token.

    A signed kind decides. Without one, the ``session:`` prefix counts only
    while ``LEGACY_TOKEN_ID_COMPAT_ENABLED`` is true.
    """
    if token_kind is not None:
        return token_kind is TokenKind.SESSION
    return LEGACY_TOKEN_ID_COMPAT_ENABLED and token_id.startswith("session:")
