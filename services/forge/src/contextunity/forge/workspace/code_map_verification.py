"""Public compatibility surface for secure Code Map generation verification."""

from __future__ import annotations

from collections.abc import Callable

from . import code_map_verification_generation as _generation
from .code_map_request import QueryRequest
from .code_map_verification_database import (
    DatabaseCommitments,
    DatabaseGeneration,
    VerifiedGeneration,
    activate,
    active_generation,
    database_connection,
    database_generation,
    database_generation_for_workspace,
    deactivate,
)
from .code_map_verification_generation import reset
from .code_map_verification_receipts import (
    captured_generation as _captured_generation,
)
from .code_map_verification_receipts import (
    secure_index_current,
)
from .code_map_verification_receipts import (
    verify_database as _verify,
)
from .identity import LocalWorkspace


def verify_snapshot(
    workspace: LocalWorkspace,
    revision: tuple[str, str],
    *,
    check: Callable[[], None] | None = None,
) -> VerifiedGeneration:
    """Validate the exact source revision explicitly captured by the direct caller."""
    if check is not None:
        check()
    generation = database_generation_for_workspace(workspace)
    if check is None:
        return _verify(workspace, revision, generation)
    return _verify(workspace, revision, generation, check=check)


async def verify(
    workspace: LocalWorkspace,
    *,
    check: Callable[[], None] | None = None,
    request: QueryRequest | None = None,
) -> VerifiedGeneration:
    """Preserve public verification while injecting patchable owner boundaries."""
    return await _generation.verify(
        workspace,
        capture=_captured_generation,
        verifier=_verify,
        check=check,
        request=request,
    )


__all__ = [
    "DatabaseCommitments",
    "DatabaseGeneration",
    "VerifiedGeneration",
    "activate",
    "active_generation",
    "database_connection",
    "database_generation",
    "database_generation_for_workspace",
    "deactivate",
    "reset",
    "secure_index_current",
    "verify",
    "verify_snapshot",
]
