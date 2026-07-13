"""Test-only helpers for CheapestViable / phase2 synapse fixtures."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from contextunity.core.narrowing import as_json_dict
from contextunity.core.types import JsonDict, is_json_dict

from contextunity.router.conductor.evidence import synapses_to_evidence


def synapses_from_fixture_rows(
    rows: Sequence[object],
    *,
    model_id_by_index: Mapping[int, str] | None = None,
) -> list[JsonDict]:
    """Normalize fixture synapse rows into Q evidence; optional model_id tags for tests.

    Phase2 seed rows lack model_id — tests tag a few rows for deterministic Q.
    """
    tagged: list[object] = []
    for idx, row in enumerate(rows):
        if not is_json_dict(row):
            continue
        payload: JsonDict = dict(row)
        action_data: JsonDict = dict(as_json_dict(payload.get("action_data")))
        if model_id_by_index is not None and idx in model_id_by_index:
            action_data = {**action_data, "model_id": model_id_by_index[idx]}
        payload["action_data"] = action_data
        tagged.append(payload)
    return synapses_to_evidence(tagged)
