"""Measurement summaries shared by CP-4 benchmark authorities."""

from __future__ import annotations

import statistics

from contextunity.core.types import JsonDict, JsonValue

JsonObject = JsonDict


def percentile(ordered: list[float], percentile_value: float) -> float:
    """Return the nearest-rank percentile from sorted non-empty samples."""
    if not ordered:
        raise ValueError("cannot calculate percentile without samples")
    index = max(0, min(len(ordered) - 1, int(len(ordered) * percentile_value) - 1))
    return ordered[index]


def summarize_samples(samples: list[float], elapsed_s: float) -> JsonObject:
    """Return the stable CP-4 receipt shape for a benchmark sample set."""
    ordered = sorted(samples)
    raw_samples: list[JsonValue] = [round(sample, 6) for sample in samples]
    return {
        "mean_ms": round(statistics.fmean(samples), 6),
        "min_ms": round(ordered[0], 6),
        "p50_ms": round(percentile(ordered, 0.50), 6),
        "p95_ms": round(percentile(ordered, 0.95), 6),
        "p99_ms": round(percentile(ordered, 0.99), 6),
        "max_ms": round(ordered[-1], 6),
        "throughput_ops_s": round(len(samples) / elapsed_s, 3),
        "raw_samples_ms": raw_samples,
    }
