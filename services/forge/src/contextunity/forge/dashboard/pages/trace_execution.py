"""Private execution-trace projection helpers for the Forge trace detail page."""

from __future__ import annotations

from contextunity.core.narrowing import (
    as_json_dict,
    as_json_dict_list,
    as_str,
    json_dict_list_as_json,
)
from contextunity.core.sdk.types import BrainReadEvidenceWire
from contextunity.core.types import JsonDict
from pydantic import ValidationError


def project_graph_first_reads(trace: JsonDict) -> None:
    """Expose only Core-validated, content-free v1 graph-first evidence."""
    control_evidence = as_json_dict(trace.get("control_evidence"))
    brain_reads = json_dict_list_as_json(_project_graph_first_brain_reads(control_evidence))
    trace["brain_reads"] = brain_reads
    trace["control_evidence"] = {"brain_reads": brain_reads}


def _project_graph_first_brain_reads(control_evidence: JsonDict) -> list[JsonDict]:
    """Reject malformed or expanded graph-first evidence before template projection."""
    projected: list[JsonDict] = []
    for raw_read in as_json_dict_list(control_evidence.get("brain_reads")):
        try:
            read = BrainReadEvidenceWire.model_validate(raw_read)
        except ValidationError:
            continue
        explanation = read.retrieval_explanation
        if read.query_kind != "graph_first" or explanation is None:
            continue
        projected.append(
            {
                "query_kind": read.query_kind,
                "requested_depth": read.requested_depth,
                "effective_depth": read.effective_depth,
                "outcome": read.outcome,
                "degraded": read.degraded,
                "queue_wait_ms": read.queue_wait_ms,
                "duration_ms": read.duration_ms,
                "retryable": read.retryable,
                "fault_ref": None,
                "retrieval_explanation": {
                    "outcome": explanation.outcome,
                    "source": explanation.source,
                    "fallback": explanation.fallback,
                    "matched_ref_count": explanation.matched_ref_count,
                },
            }
        )
    return projected


def graph_flow_for_steps(steps: list[JsonDict]) -> list[str]:
    """Collect the ordered distinct tool journey for dashboard graph metadata."""
    graph_flow: list[str] = []
    seen_tools: set[str] = set()

    def collect(current_steps: list[JsonDict]) -> None:
        for step in current_steps:
            tool = as_str(step.get("tool"))
            step_type = as_str(step.get("type"))
            if tool and step_type in ("tool", "tool_call", "assistant") and tool not in seen_tools:
                seen_tools.add(tool)
                graph_flow.append(tool)
            children = as_json_dict_list(step.get("children"))
            if children:
                collect(children)

    collect(steps)
    return graph_flow


def provenance_has_pii(provenance_entry: str) -> bool:
    """Recognize only the existing closed provenance markers for PII masking."""
    return (
        provenance_entry.startswith("pii:")
        or provenance_entry == "privacy:pii_applied"
        or provenance_entry.startswith("privacy:pii")
    )
