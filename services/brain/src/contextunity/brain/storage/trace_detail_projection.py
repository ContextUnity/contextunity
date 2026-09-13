"""Closed v7 evidence projection shared by Brain admin-detail backends."""

from __future__ import annotations

from contextunity.core.narrowing import as_json_dict, as_json_dict_list, json_dict_list_as_json
from contextunity.core.sdk.types import BrainReadEvidenceWire
from contextunity.core.types import JsonDict, JsonValue
from pydantic import ValidationError

_GRAPH_FIRST_TRACE_SCHEMA_VERSION = "contextunity.execution-trace/v7"


def v7_control_evidence_for_detail(
    trace_schema_version: str, control_evidence: JsonValue | None
) -> JsonDict | None:
    """Return the Forge-consumable, content-free v7 detail evidence only."""
    if trace_schema_version != _GRAPH_FIRST_TRACE_SCHEMA_VERSION:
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
