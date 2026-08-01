"""Stage: Build ingestion report for taxonomy and shadow artifacts.

This stage is intentionally read-only with respect to core artifacts:
- Reads: taxonomy.json and shadow/*.jsonl
- Writes: output/_processing/report/ingestion_report.json

Used as guardrails to make ingestion iterations measurable and predictable.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from contextunity.core import get_contextunit_logger
from contextunity.core.narrowing import as_int
from contextunity.core.parsing import json_loads
from contextunity.core.types import JsonDict, is_json_dict

from ..config import get_assets_paths
from ..settings import IngestionConfig

logger = get_contextunit_logger(__name__)


def _count_jsonl_lines(path: Path, *, hard_cap: int = 2_000_000) -> int:
    """Count non-empty lines in a jsonl file (bounded to avoid runaway memory)."""
    if not path.exists():
        return 0
    n = 0
    # Stream bytes to avoid loading large files.
    with open(path, "rb") as f:
        for raw in f:
            if n >= hard_cap:
                break
            if raw.strip():
                n += 1
    return n


def _load_optional_json_object(path: Path) -> JsonDict | None:
    if not path.exists():
        return None
    loaded = json_loads(path.read_text(encoding="utf-8"))
    if not is_json_dict(loaded):
        raise ValueError(f"report artifact must contain a JSON object: {path}")
    return loaded


def _taxonomy_stats(taxonomy_path: Path) -> JsonDict:
    tax = _load_optional_json_object(taxonomy_path) or {}
    cats = tax.get("categories", {})
    canonical_map = tax.get("canonical_map", {})

    cat_keyword_counts: list[int] = []
    if isinstance(cats, dict):
        for _, cat_data in cats.items():
            if not isinstance(cat_data, dict):
                continue
            kws = cat_data.get("keywords", [])
            if isinstance(kws, list):
                cat_keyword_counts.append(len([k for k in kws if isinstance(k, str) and k.strip()]))

    cat_keyword_counts_sorted = sorted(cat_keyword_counts)
    return {
        "path": str(taxonomy_path),
        "exists": taxonomy_path.exists(),
        "categories_count": len(cats) if isinstance(cats, dict) else 0,
        "canonical_map_count": (len(canonical_map) if isinstance(canonical_map, dict) else 0),
        "total_keywords": as_int(tax.get("total_count")),
        "category_keyword_counts": {
            "min": cat_keyword_counts_sorted[0] if cat_keyword_counts_sorted else 0,
            "p50": (
                cat_keyword_counts_sorted[len(cat_keyword_counts_sorted) // 2]
                if cat_keyword_counts_sorted
                else 0
            ),
            "p90": (
                cat_keyword_counts_sorted[int(len(cat_keyword_counts_sorted) * 0.9)]
                if cat_keyword_counts_sorted
                else 0
            ),
            "max": cat_keyword_counts_sorted[-1] if cat_keyword_counts_sorted else 0,
        },
    }


def _shadow_stats(shadow_dir: Path, *, types: list[str]) -> JsonDict:
    per_type: JsonDict = {}
    total = 0
    for t in types:
        p = shadow_dir / f"{t}.jsonl"
        cnt = _count_jsonl_lines(p)
        per_type[t] = {"path": str(p), "exists": p.exists(), "records": cnt}
        total += cnt
    return {"total_records": total, "per_type": per_type}


def build_ingestion_report(
    *,
    config: IngestionConfig,
    types: list[str] | None = None,
) -> Path:
    """Build a single JSON report summarizing ingestion artifacts."""
    paths = get_assets_paths(config)
    processing = paths["processing"] / "report"
    processing.mkdir(parents=True, exist_ok=True)

    types_out = list(types or ["video", "book", "qa", "web", "knowledge"])

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "artifacts": {
            "taxonomy": _taxonomy_stats(paths["taxonomy"]),
            "shadow": _shadow_stats(paths["shadow"], types=types_out),
        },
    }

    out_path = processing / "ingestion_report.json"
    _ = out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("report: wrote %s", out_path)
    return out_path
