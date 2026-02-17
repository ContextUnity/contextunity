"""Privacy nodes — anonymize/deanonymize SQL results for PII protection."""

from __future__ import annotations

import logging

from langchain_core.tools import BaseTool

from contextrouter.cortex.graphs.sql_analytics.state import SqlAnalyticsState

logger = logging.getLogger(__name__)


def make_anonymize_node(
    *,
    pii_masking: bool,
    anonymize_tool: BaseTool | None,
):
    """Create the anonymize_results node closure.

    Approach: collect unique text values across all rows, anonymize each
    individually (guarantees exact 1:1 mapping), then apply the mapping.
    Same session_id ensures consistent tokens across calls.
    """

    async def anonymize_results_node(state: SqlAnalyticsState):
        """Mask PII in SQL result rows before LLM sees them."""
        if not pii_masking or not anonymize_tool:
            return {}

        sql_result = state.get("sql_result") or {}
        rows = sql_result.get("rows", []) if isinstance(sql_result, dict) else []
        if not rows:
            return {}

        metadata = state.get("metadata") or {}
        session_id = metadata.get("session_id", "sql-analytics")

        # 1. Collect unique text values
        unique_vals: set[str] = set()
        for row in rows:
            if not isinstance(row, dict):
                continue
            for val in row.values():
                if isinstance(val, str) and len(val) > 1:
                    unique_vals.add(val)

        if not unique_vals:
            return {}

        # 2. Anonymize each unique value → build mapping
        mapping: dict[str, str] = {}  # original → masked
        total_entities = 0
        all_entity_types: list[str] = []

        for val in unique_vals:
            try:
                result = await anonymize_tool.ainvoke({"text": val, "session_id": session_id})
                if isinstance(result, dict) and result.get("entities_masked", 0) > 0:
                    masked = result["anonymized_text"]
                    mapping[val] = masked
                    total_entities += result["entities_masked"]
                    for et in result.get("entity_types", []):
                        if et not in all_entity_types:
                            all_entity_types.append(et)
            except Exception as e:
                logger.debug("anonymize_results: skip value, error: %s", e)

        if not mapping:
            logger.info("anonymize_results: no PII found in %d unique values", len(unique_vals))
            return {}

        # 3. Apply mapping to build masked rows (keep originals safe)
        original_rows = [dict(r) if isinstance(r, dict) else r for r in rows]
        masked_rows = []
        for row in rows:
            if not isinstance(row, dict):
                masked_rows.append(row)
                continue
            new_row = {}
            for col, val in row.items():
                if isinstance(val, str) and val in mapping:
                    new_row[col] = mapping[val]
                else:
                    new_row[col] = val
            masked_rows.append(new_row)

        # 4. Log preview (first 5 mappings)
        preview = [f"'{k}' → '{v}'" for k, v in list(mapping.items())[:5]]
        logger.info(
            "anonymize_results: %d entities %s, %d/%d values masked | %s",
            total_entities,
            all_entity_types[:5],
            len(mapping),
            len(unique_vals),
            " | ".join(preview),
        )

        masked_result = dict(sql_result)
        masked_result["rows"] = masked_rows

        return {
            "sql_result": masked_result,
            "_original_rows": original_rows,
        }

    return anonymize_results_node


def make_deanonymize_node():
    """Create the deanonymize_results node closure."""

    async def deanonymize_results_node(state: SqlAnalyticsState):
        """Restore original (real) data in final components for user display."""
        original_rows = state.get("_original_rows")
        if not original_rows:
            return {}

        components = state.get("components") or []
        restored = []
        for comp in components:
            if isinstance(comp, dict) and comp.get("type") == "table":
                comp = dict(comp)
                comp["rows"] = original_rows[:200]
            restored.append(comp)

        logger.info(
            "deanonymize_results: restored %d original rows in %d components",
            len(original_rows),
            len(restored),
        )
        return {"components": restored}

    return deanonymize_results_node


__all__ = ["make_anonymize_node", "make_deanonymize_node"]
