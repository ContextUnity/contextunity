"""Module providing Module docstring is missing capabilities."""

from dataclasses import dataclass


@dataclass
class ProjectPolicy:
    """Per-project policy record."""

    project_id: str
    # 1h default — short-TTL-first (see the Token Revocation Model plan).
    # SessionTokenBackend auto-refreshes at exp-300s, so this is transparent
    # to callers; raise via update_policy(max_ttl_seconds=...) when needed.
    max_ttl_seconds: int = 3600
    allowed_permissions: tuple[str, ...] = ()
    # Admin-provisioned tenant grant scope beyond the project's own id (v1alpha7
    # Phase E1 — see set_tenants). issue_session_token clamps requested
    # session-token allowed_tenants to this set unioned with {project_id}.
    allowed_tenants: tuple[str, ...] = ()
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
