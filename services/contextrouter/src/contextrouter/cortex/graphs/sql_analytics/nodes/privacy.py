"""Privacy nodes — anonymize/deanonymize SQL results via ContextZero.

PII mappings live in Zero's ephemeral session (encrypted, TTL-scoped).
The graph state never holds reverse maps — only Zero can restore.

Flow (when pii_masking=True):
    execute_sql
      → anonymize_results   — mask PII in sql_result, save _original_rows
      → verifier             — LLM sees PER_xxxx tokens
      → visualizer           — LLM generates components with PER_xxxx tokens
      → deanonymize_results  — restore real data, destroy session
      → reflect
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import Any

from langchain_core.tools import BaseTool

from contextrouter.cortex.graphs.sql_analytics.helpers import StepTimer, step
from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState

logger = logging.getLogger(__name__)

# Columns structurally known to contain PII.
_PII_COLUMNS = frozenset(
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

# Token prefixes emitted by Zero masker.
_TOKEN_PREFIXES = ("PER_", "PHN_", "EML_", "RNO_")


def make_anonymize_node(
    *,
    pii_masking: bool,
    anonymize_tool: BaseTool | None,
):
    """Mask PII values in SQL results before any LLM sees them.

    Sends **concurrent** requests to Zero for all unique PII values,
    then applies the forward map to every row.
    """

    async def anonymize_results(state: SqlAnalyticsState) -> dict[str, Any]:
        if not pii_masking or not anonymize_tool:
            return {}

        sql_result = state.get("sql_result")
        if not isinstance(sql_result, dict):
            return {}

        rows = sql_result.get("rows", [])
        columns = sql_result.get("columns", [])
        if not rows:
            return {}

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id") or f"pii-{uuid.uuid4().hex[:12]}"

        # 1. Identify PII columns by name convention
        pii_cols = [c for c in columns if c.lower() in _PII_COLUMNS]
        if not pii_cols:
            return {}

        # 2. Collect unique non-empty PII values
        unique_values = {
            row[col]
            for row in rows
            if isinstance(row, dict)
            for col in pii_cols
            if isinstance(row.get(col), str) and row[col]
        }
        if not unique_values:
            return {}

        # 3. Mask via Zero — all calls concurrent
        async def _mask_one(val: str) -> tuple[str, str | None]:
            try:
                result = await anonymize_tool.ainvoke(
                    {"text": val, "session_id": session_id},
                )
                masked = result.get("anonymized_text", val) if isinstance(result, dict) else val
                return (val, masked) if masked != val else (val, None)
            except Exception as e:
                logger.debug("anonymize: skip '%s…': %s", val[:20], e)
                return (val, None)

        timer = StepTimer()
        with timer:
            pairs = await asyncio.gather(*[_mask_one(v) for v in unique_values])
        forward = {real: masked for real, masked in pairs if masked}

        if not forward:
            logger.info("anonymize_results: no PII detected in %d values", len(unique_values))
            return {}

        # 4. Build masked rows, preserve originals
        original_rows = [dict(r) if isinstance(r, dict) else r for r in rows]
        masked_rows = []
        for row in rows:
            if not isinstance(row, dict):
                masked_rows.append(row)
                continue
            masked_rows.append(
                {
                    col: forward.get(val, val) if isinstance(val, str) else val
                    for col, val in row.items()
                }
            )

        logger.info(
            "anonymize_results: masked %d values in %s (session=%s)",
            len(forward),
            pii_cols,
            session_id,
        )

        return {
            "sql_result": {**sql_result, "rows": masked_rows},
            "_original_rows": original_rows,
            "metadata": {**metadata, "session_id": session_id},
            "_steps": [
                step(
                    "anonymize_results",
                    timer=timer,
                    request={"pii_columns": pii_cols, "unique_values": len(unique_values)},
                    result={"entities_masked": len(forward)},
                    entities_masked=len(forward),
                    pii_columns=pii_cols,
                )
            ],
        }

    return anonymize_results


def _has_tokens(text: str) -> bool:
    """Check if a string contains any Zero PII tokens."""
    return any(prefix in text for prefix in _TOKEN_PREFIXES)


def make_deanonymize_node(
    *,
    deanonymize_tool: BaseTool | None,
    destroy_session_tool: BaseTool | None,
):
    """Restore PII in final components, then destroy the ephemeral session.

    Strategy:
      - Table components: swap rows from _original_rows (instant, no gRPC).
      - Text/chart components containing tokens: batch-deanonymize via Zero.
    """

    async def deanonymize_results(state: SqlAnalyticsState) -> dict[str, Any]:
        if not deanonymize_tool:
            return {}

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id")
        if not session_id:
            return {}

        components = state.get("components") or []
        if not components:
            return {}

        original_rows = state.get("_original_rows")
        restored = []
        zero_tasks: list[tuple[int, str]] = []  # (index, json_blob)

        for i, comp in enumerate(components):
            if not isinstance(comp, dict):
                restored.append(comp)
                continue

            if comp.get("type") == "table" and original_rows:
                # Tables: swap with real data directly — no Zero round-trip
                restored.append({**comp, "rows": original_rows[:200]})
            else:
                restored.append(comp)
                # Check if this component has PII tokens worth restoring
                blob = json.dumps(comp, ensure_ascii=False)
                if _has_tokens(blob):
                    zero_tasks.append((i, blob))

        timer = StepTimer()
        with timer:
            # Deanonymize non-table components via Zero
            for idx, blob in zero_tasks:
                try:
                    result = await deanonymize_tool.ainvoke(
                        {"text": blob, "session_id": session_id},
                    )
                    if isinstance(result, str):
                        restored[idx] = json.loads(result)
                except Exception as e:
                    logger.debug("deanonymize: component %d failed: %s", idx, e)

            # Destroy ephemeral session — wipes encryption keys from RAM
            if destroy_session_tool:
                try:
                    await destroy_session_tool.ainvoke({"session_id": session_id})
                except Exception as e:
                    logger.warning("deanonymize: session destroy failed: %s", e)

        tables_restored = sum(
            1 for c in restored if isinstance(c, dict) and c.get("type") == "table"
        )

        logger.info(
            "deanonymize_results: %d components (%d tables restored, %d text-deanonymized, session=%s)",
            len(restored),
            tables_restored,
            len(zero_tasks),
            session_id,
        )

        return {
            "components": restored,
            "_steps": [
                step(
                    "deanonymize_results",
                    timer=timer,
                    request={"session_id": session_id, "components": len(components)},
                    result={
                        "tables_restored": tables_restored,
                        "texts_deanonymized": len(zero_tasks),
                    },
                    tables_restored=tables_restored,
                    texts_deanonymized=len(zero_tasks),
                )
            ],
        }

    return deanonymize_results


__all__ = ["make_anonymize_node", "make_deanonymize_node"]
