"""Fail-closed user binding for persisted execution-trace artifacts."""

from __future__ import annotations

from contextunity.core.types import JsonDict, is_json_dict, is_object_dict

from contextunity.brain.core.exceptions import BrainValidationError


def stored_artifact_user_id(blob: object) -> str | None:
    """Return the persisted identity user, or None when the row is unbound."""
    if not is_object_dict(blob):
        return None
    identity = blob.get("identity")
    if not is_object_dict(identity):
        return None
    user_id = identity.get("user_id")
    if isinstance(user_id, str) and user_id.strip():
        return user_id
    return None


def require_stored_artifact_user(blob: object, user_id: str) -> None:
    """Deny a missing, empty, or mismatched persisted artifact user."""
    stored = stored_artifact_user_id(blob)
    if stored is None or stored != user_id:
        raise BrainValidationError("trace artifact user binding denied")


def require_row_artifact_user(envelope: object, archive_receipt: object, user_id: str) -> None:
    """Bind one row through envelope identity, else archive/tombstone identity."""
    stored_blob = envelope if stored_artifact_user_id(envelope) is not None else archive_receipt
    require_stored_artifact_user(stored_blob, user_id)


def identity_tombstone(*blobs: object) -> JsonDict:
    """Keep only the bound identity on a purged tombstone."""
    for blob in blobs:
        if not is_object_dict(blob):
            continue
        identity = blob.get("identity")
        if is_json_dict(identity) and stored_artifact_user_id(blob) is not None:
            tombstone: JsonDict = {"identity": identity}
            return tombstone
    raise BrainValidationError("trace artifact user binding denied")


__all__ = [
    "identity_tombstone",
    "require_row_artifact_user",
    "require_stored_artifact_user",
    "stored_artifact_user_id",
]
