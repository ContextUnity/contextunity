"""Module providing Module docstring is missing capabilities."""

from .core import ShieldDBCore
from .models import ProjectKeyRecord, ProjectPolicy
from .pki import ShieldDBPKIMixin
from .policy import ShieldDBPolicyMixin
from .revocation import ShieldDBRevocationMixin


class ShieldDB(ShieldDBPKIMixin, ShieldDBPolicyMixin, ShieldDBRevocationMixin):
    """SQLite-backed PKI database for Shield.

    All private keys are encrypted with SHIELD_MASTER_KEY using Fernet.
    Plaintext storage is allowed only when callers explicitly pass
    ``dev_mode=True`` for local development or tests.
    """


__all__ = [
    "ProjectKeyRecord",
    "ProjectPolicy",
    "ShieldDB",
    "ShieldDBCore",
]
