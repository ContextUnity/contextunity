"""Minimal model catalog loader for Phase 3 M02 extraction (M05 expands this)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from contextunity.core.narrowing import as_float, as_str, as_str_list
from contextunity.core.parsing import yaml_load
from contextunity.core.types import is_json_dict


@dataclass(frozen=True)
class ModelCatalogEntry:
    model_id: str
    provider: str
    input_cost_per_1k: float
    output_cost_per_1k: float
    quality_floor: float
    capabilities: frozenset[str]


def _parse_entry(raw: object) -> ModelCatalogEntry | None:
    if not is_json_dict(raw):
        return None
    model_id = as_str(raw.get("id"))
    if not model_id:
        return None
    capabilities = frozenset(as_str_list(raw.get("capabilities")))
    return ModelCatalogEntry(
        model_id=model_id,
        provider=as_str(raw.get("provider"), default="unknown"),
        input_cost_per_1k=as_float(raw.get("input_cost_per_1k")),
        output_cost_per_1k=as_float(raw.get("output_cost_per_1k")),
        quality_floor=as_float(raw.get("quality_floor"), default=0.5),
        capabilities=capabilities,
    )


def load_model_catalog(path: str | Path) -> list[ModelCatalogEntry]:
    """Load a versioned ``models.yml`` catalog for deterministic tests."""
    from io import StringIO

    text = Path(path).read_text(encoding="utf-8")
    data = yaml_load(StringIO(text))
    if not is_json_dict(data):
        return []
    models_raw = data.get("models")
    if not isinstance(models_raw, list):
        return []
    out: list[ModelCatalogEntry] = []
    for item in models_raw:
        entry = _parse_entry(item)
        if entry is not None:
            out.append(entry)
    return out


def estimate_cost_usd(
    entry: ModelCatalogEntry,
    *,
    input_tokens: int = 500,
    output_tokens: int = 200,
) -> float:
    return (input_tokens / 1000.0) * entry.input_cost_per_1k + (
        output_tokens / 1000.0
    ) * entry.output_cost_per_1k


def select_cheapest_extract_model(
    catalog: list[ModelCatalogEntry],
    *,
    max_cost_usd: float,
    pinned_model: str | None = None,
) -> ModelCatalogEntry | None:
    """Pick the cheapest catalog row that supports extraction within budget."""
    candidates = [m for m in catalog if "extract" in m.capabilities or not m.capabilities]
    if pinned_model:
        for entry in candidates:
            if entry.model_id == pinned_model:
                if estimate_cost_usd(entry) <= max_cost_usd:
                    return entry
                return None
    scored: list[tuple[float, ModelCatalogEntry]] = []
    for entry in candidates:
        cost = estimate_cost_usd(entry)
        if cost <= max_cost_usd:
            scored.append((cost, entry))
    if not scored:
        return None
    return sorted(scored, key=lambda row: row[0])[0][1]


__all__ = [
    "ModelCatalogEntry",
    "estimate_cost_usd",
    "load_model_catalog",
    "select_cheapest_extract_model",
]
