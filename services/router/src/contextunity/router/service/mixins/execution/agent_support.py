"""Shared helpers for unary and streaming agent execution."""

from __future__ import annotations

from contextunity.core.types import is_json_dict

from contextunity.router.cortex.types import ExecutionMetadata


def _payload_dict(obj: object) -> dict[str, object]:
    """Coerce an object into a ``dict[str, object]`` for protobuf."""
    if is_json_dict(obj):
        return dict(obj)
    return {"output": obj}


def _metadata_has_pii_masking(metadata: ExecutionMetadata) -> bool:
    """Return True when any registered node enables PII masking."""
    project_cfg = metadata.get("project_config")
    if not is_json_dict(project_cfg):
        return False
    nodes_raw = project_cfg.get("nodes")
    if not isinstance(nodes_raw, list):
        return False
    for node_cfg in nodes_raw:
        if is_json_dict(node_cfg) and node_cfg.get("pii_masking") is True:
            return True
    return False


async def _destroy_pii_session(metadata: ExecutionMetadata) -> None:
    """Destroy ephemeral PII session keys when masking was active."""
    if not _metadata_has_pii_masking(metadata):
        return
    from contextunity.router.cortex.utils.pii import PiiSession

    session_id = str(metadata.get("session_id", "default"))
    PiiSession(session_id).destroy()


__all__ = ["_destroy_pii_session", "_payload_dict"]
