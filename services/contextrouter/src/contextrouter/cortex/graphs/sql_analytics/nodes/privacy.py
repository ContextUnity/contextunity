"""Privacy nodes — anonymize/deanonymize SQL results via ContextZero.

All PII mappings live in ContextZero's ephemeral session store
(encrypted, TTL-scoped). The graph state never holds reverse maps.

Flow:
    anonymize_results  — mask PII values via Zero, save original rows
    deanonymize_results — restore PII in final components via Zero, destroy session
"""

from __future__ import annotations

import json
import logging
import uuid
from typing import Any

from langchain_core.tools import BaseTool

from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState

logger = logging.getLogger(__name__)

# Columns known to contain PII (person names, codes, etc.)
_PII_COLUMN_NAMES = frozenset(
    {
        "doctor_name",
        "name",
        "patient_name",
        "patient_code",
        "doctor",
        "patient",
        "referred_by",
        "referral_name",
    }
)


def make_anonymize_node(
    *,
    pii_masking: bool,
    anonymize_tool: BaseTool | None,
):
    """Create the anonymize_results node.

    Uses ContextZero for all masking.  The tool stores every
    (real_value → token) pair in Zero's ephemeral session,
    so deanonymize can restore them later without the graph
    ever holding a reverse map.
    """

    async def anonymize_results_node(state: SqlAnalyticsState) -> dict[str, Any]:
        """Mask PII in SQL result rows before LLM sees them."""
        if not pii_masking or not anonymize_tool:
            return {}

        sql_result = state.get("sql_result") or {}
        rows = sql_result.get("rows", []) if isinstance(sql_result, dict) else []
        columns = sql_result.get("columns", []) if isinstance(sql_result, dict) else []
        if not rows:
            return {}

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id") or f"pii-{uuid.uuid4().hex[:12]}"

        # ── Identify PII columns structurally ──
        pii_cols = [c for c in columns if c.lower() in _PII_COLUMN_NAMES]
        if not pii_cols:
            logger.debug("anonymize_results: no PII columns found in %s", columns)
            return {}

        # ── Collect unique PII values ──
        unique_values: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            for col in pii_cols:
                val = row.get(col)
                if isinstance(val, str) and val:
                    unique_values.add(val)

        if not unique_values:
            return {}

        # ── Mask each value via Zero (builds session store) ──
        forward: dict[str, str] = {}
        for val in unique_values:
            try:
                result = await anonymize_tool.ainvoke(
                    {"text": val, "session_id": session_id},
                )
                if isinstance(result, dict):
                    masked = result.get("anonymized_text", val)
                    if masked != val:
                        forward[val] = masked
            except Exception as e:
                logger.debug("anonymize_results: Zero skip for '%s…': %s", val[:20], e)

        if not forward:
            logger.info("anonymize_results: Zero found no PII in %d values", len(unique_values))
            return {}

        # ── Apply mapping to rows ──
        original_rows = [dict(r) if isinstance(r, dict) else r for r in rows]
        masked_rows = []
        for row in rows:
            if not isinstance(row, dict):
                masked_rows.append(row)
                continue
            new_row = {}
            for col, val in row.items():
                if isinstance(val, str) and val in forward:
                    new_row[col] = forward[val]
                else:
                    new_row[col] = val
            masked_rows.append(new_row)

        logger.info(
            "anonymize_results: masked %d unique values in columns %s (session=%s)",
            len(forward),
            pii_cols,
            session_id,
        )

        masked_result = dict(sql_result)
        masked_result["rows"] = masked_rows

        return {
            "sql_result": masked_result,
            "_original_rows": original_rows,
            # session_id is propagated so deanonymize can find it
            "metadata": {**metadata, "session_id": session_id},
        }

    return anonymize_results_node


def make_deanonymize_node(
    *,
    deanonymize_tool: BaseTool | None,
    destroy_session_tool: BaseTool | None,
):
    """Create the deanonymize_results node.

    Walks every string in every component and asks ContextZero
    to restore PII tokens from the ephemeral session.
    After restoration, destroys the session (wipes keys from RAM).
    """

    async def _deanonymize_value(
        v: Any,
        session_id: str,
    ) -> Any:
        """Recursively deanonymize strings via Zero."""
        if isinstance(v, str) and v:
            try:
                restored = await deanonymize_tool.ainvoke(
                    {"text": v, "session_id": session_id},
                )
                return restored if isinstance(restored, str) else v
            except Exception:
                return v
        if isinstance(v, dict):
            return {k: await _deanonymize_value(val, session_id) for k, val in v.items()}
        if isinstance(v, list):
            return [await _deanonymize_value(item, session_id) for item in v]
        return v

    async def deanonymize_results_node(state: SqlAnalyticsState) -> dict[str, Any]:
        """Restore original PII in final components for user display."""
        if not deanonymize_tool:
            return {}

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id")
        if not session_id:
            return {}

        components = state.get("components") or []
        if not components:
            return {}

        # ── Batch deanonymize: serialize → deanonymize → deserialize ──
        # This minimizes round-trips to Zero.
        blob = json.dumps(components, ensure_ascii=False)
        try:
            restored_blob = await deanonymize_tool.ainvoke(
                {"text": blob, "session_id": session_id},
            )
            if isinstance(restored_blob, str):
                restored = json.loads(restored_blob)
            else:
                restored = components
        except (json.JSONDecodeError, Exception) as e:
            logger.warning("deanonymize_results: batch restore failed: %s", e)
            restored = components

        logger.info(
            "deanonymize_results: restored PII in %d components (session=%s)",
            len(restored),
            session_id,
        )

        # ── Destroy ephemeral session ──
        if destroy_session_tool:
            try:
                await destroy_session_tool.ainvoke({"session_id": session_id})
                logger.debug("deanonymize_results: session %s destroyed", session_id)
            except Exception as e:
                logger.warning("deanonymize_results: session destroy failed: %s", e)

        return {"components": restored}

    return deanonymize_results_node


__all__ = ["make_anonymize_node", "make_deanonymize_node"]
