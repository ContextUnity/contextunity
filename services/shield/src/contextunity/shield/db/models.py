"""Module providing Module docstring is missing capabilities."""

from dataclasses import dataclass


@dataclass
class ProjectPolicy:
    """Per-project policy record."""

    project_id: str
    max_ttl_seconds: int = 86400  # 24h default
    allowed_permissions: tuple[str, ...] = ()
    created_at: float = 0.0
    updated_at: float = 0.0


@dataclass
class ProjectKeyRecord:
    """Per-project key record."""

    project_id: str
    kid: str
    public_key_b64: str
    algorithm: str = "ed25519"
    hmac_secret: str | None = None  # Present if project also uses HMAC
    admin_token: str | None = None  # Present ONLY exactly when created/rotated out
    admin_token_hash: str | None = None
    created_at: float = 0.0
    rotated_at: float = 0.0
    rotation_count: int = 0
