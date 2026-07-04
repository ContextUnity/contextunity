"""Feature-flagged PassByRef middleware for platform node dispatch.

Off by default: with ``CU_ENABLE_PASSBYREF`` unset (or falsy), platform tool
output is stored inline exactly as before — zero behavior change. Set it to
``1``/``true`` to opt a Router process into converting large (wrapped-mode)
platform tool results into a Blackboard PassByRef envelope before they land
in graph state, so downstream hops that don't need the full payload don't
carry a copy of it through every node.

Scoped to "wrapped" output mode only. "direct" mode's dict *is* the state
update (specific required keys like ``_last_node``) — replacing it with a
reference envelope would corrupt graph execution, not just shrink a payload.

Phase boundary (CP-1b): this middleware covers the *create* side only.
Runtime consumers that resolve envelopes back to content are Phase 2+ scope
(BrainSynapse memory injection and experience writes consume refs — see
``planner/roadmap/phase-02/phase-02.md`` "PassByRef" invariants); until then
refs are resolved explicitly via ``contextunity.core.passbyref.
resolve_pass_by_ref[_batch]`` or a downstream ``platform:brain_blackboard_read``
node. Do not enable the flag on graphs whose downstream nodes read the wrapped
payload inline without one of those resolve paths.
"""

from __future__ import annotations

import re

from contextunity.core.config import get_core_config
from contextunity.core.passbyref import (
    is_pass_by_ref,
    maybe_pass_by_ref,
    payload_size_bytes,
)
from contextunity.core.sdk.contextunit import ContextUnit
from contextunity.core.tokens import ContextToken
from contextunity.core.types import is_json_dict

from ...compiler.platform_tools.brain.client import get_brain_client
from ...types import GraphState


def passbyref_enabled() -> bool:
    """Feature flag gate; off by default."""
    return get_core_config().enable_passbyref


def _ltree_label(value: str) -> str:
    """Sanitize a string into a valid ltree label (``[a-zA-Z0-9_]+``).

    Tenant IDs and node names both commonly contain hyphens (e.g.
    ``tenant-a``), which Brain's ``_LTREE_PATTERN`` rejects outright.
    """
    return re.sub(r"[^a-zA-Z0-9_]", "_", value) or "_"


async def maybe_convert_result_to_ref(
    result: object,
    *,
    state: GraphState,
    node_name: str,
) -> object:
    """Wrap a platform tool's wrapped-mode dict result in a PassByRef
    envelope when the flag is on and the result is large. Returns ``result``
    unchanged (no-op) when the flag is off, ``result`` isn't a dict, or no
    token/tenant is available in state to write to Blackboard with — this
    middleware never turns a working call into a failing one.
    """
    config = get_core_config()
    if not config.enable_passbyref or not is_json_dict(result):
        return result
    if is_pass_by_ref(result) or payload_size_bytes(result) <= config.passbyref_threshold_bytes:
        return result

    token = state.get("__token__")
    tenant_id = state.get("tenant_id")
    if not isinstance(token, ContextToken) or not tenant_id:
        return result

    brain_client = get_brain_client(tenant_id, token)
    unit = ContextUnit(payload=dict(result))
    converted = await maybe_pass_by_ref(
        unit,
        tenant_id=tenant_id,
        scope_path=f"{_ltree_label(tenant_id)}.passbyref.{_ltree_label(node_name)}",
        brain_client=brain_client,
        threshold_bytes=config.passbyref_threshold_bytes,
        ttl_seconds=config.passbyref_ttl_seconds or None,
        created_by=f"router:auto_passbyref:{node_name}",
    )
    # Graph state carries plain dicts, not ContextUnits, so the provenance
    # appended by maybe_pass_by_ref would be lost with the throwaway unit —
    # carry it inside the envelope instead (phase-01 §1.5 "preserve
    # provenance"); resolve_pass_by_ref[_batch] merges it back into the
    # resolved unit's provenance.
    envelope = dict(converted.payload)
    envelope["provenance"] = list(converted.provenance)
    return envelope


__all__ = ["passbyref_enabled", "maybe_convert_result_to_ref"]
