"""Closed v1 evidence projection shared by Brain admin-detail backends."""

from __future__ import annotations

from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.sdk.execution_trace import TERMINAL_TRACE_SCHEMA_V1
from contextunity.core.sdk.types import BrainReadEvidenceWire
from contextunity.core.types import JsonDict, JsonValue
from pydantic import ValidationError


def control_evidence_for_detail(
    trace_schema_version: str, control_evidence: JsonValue | None
) -> JsonDict | None:
    """Return Forge-consumable, content-free v1 detail evidence only."""
    if trace_schema_version != TERMINAL_TRACE_SCHEMA_V1:
        return None
    control = as_json_dict(control_evidence)
    brain_reads: list[JsonDict] = []
    for raw_read in as_json_dict_list(control.get("brain_reads")):
        try:
            read = BrainReadEvidenceWire.model_validate(raw_read)
        except ValidationError:
            continue
        brain_reads.append(as_json_dict(read.model_dump(mode="json")))
    return {"brain_reads": json_dict_list_as_json(brain_reads)}
