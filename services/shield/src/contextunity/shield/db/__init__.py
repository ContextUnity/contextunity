"""Module providing Module docstring is missing capabilities."""

from .core import ShieldDBCore
from .models import ProjectKeyRecord, ProjectPolicy
from .pki import ShieldDBPKIMixin
from .policy import ShieldDBPolicyMixin


class ShieldDB(ShieldDBPKIMixin, ShieldDBPolicyMixin):
    """SQLite-backed PKI database for Shield.

    All private keys are encrypted with SHIELD_MASTER_KEY using Fernet.
    Plaintext storage is allowed only when callers explicitly pass
    ``dev_mode=True`` for local development or tests.

    Token revocation is NOT stored here — it is enforced exclusively via the
    Redis-backed ``contextunity.shield.revocation.RevocationStore`` (see the
    Token Revocation Model plan). A local SQLite revocation table existed
    previously but was never read by the enforcement path.
    """


__all__ = [
    "ProjectKeyRecord",
    "ProjectPolicy",
    "ShieldDB",
    "ShieldDBCore",
]
