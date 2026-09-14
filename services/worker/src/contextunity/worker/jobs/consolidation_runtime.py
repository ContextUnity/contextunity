"""Engine-neutral bounded execution body for a Brain-issued consolidation job."""

from __future__ import annotations

import hashlib
from collections import Counter
from uuid import NAMESPACE_URL, uuid5

from contextunity.core.consolidation import (
    CONSOLIDATION_ACTIVITY_SLOTS,
    ConsolidationActivityResult,
    ConsolidationActivitySlot,
    ConsolidationDraft,
    ConsolidationEvidenceSnapshot,
    ConsolidationJob,
    ConsolidationWorkerResult,
)
from contextunity.core.types import ContextUnitPayload


def _draft_markdown(snapshot: ConsolidationEvidenceSnapshot) -> str:
    """Compile bounded Markdown solely from Brain-redacted immutable analysis."""
    evidence = "\n".join(f"- {entry.redacted_analysis[:512].replace(chr(10), ' ')}" for entry in snapshot.entries)
    return f"# Consolidation draft\n\n## Redacted evidence\n{evidence}"


def _activity_outputs(snapshot: ConsolidationEvidenceSnapshot) -> dict[str, str]:
    """Return the four fixed branch outputs without selecting or resolving evidence."""
    kinds = ", ".join(
        f"{kind}:{count}"
        for kind, count in sorted(Counter(entry.evidence_ref.kind for entry in snapshot.entries).items())
    )
    markdown = _draft_markdown(snapshot)
    return {
        "grouping": f"evidence_count={len(snapshot.entries)}; kinds={kinds}",
        "support_contradiction": f"redacted_analysis_chars={sum(len(entry.redacted_analysis) for entry in snapshot.entries)}",
        "draft": markdown,
        "quality": f"draft_chars={len(markdown)}; evidence_count={len(snapshot.entries)}",
    }


def _activity_result(
    job: ConsolidationJob,
    *,
    slot_id: ConsolidationActivitySlot,
    redacted_output: str,
) -> ConsolidationActivityResult:
    """Bind a deterministic branch output to the immutable job and snapshot pins."""
    snapshot = job.snapshot
    if snapshot is None:
        raise ValueError("consolidation activity requires a materialized snapshot")
    content_hash = hashlib.sha256(redacted_output.encode("utf-8")).hexdigest()
    return ConsolidationActivityResult(
        run_id=job.run_id,
        tenant_id=job.tenant_id,
        project_id=job.project_id,
        plan_digest=job.plan_digest,
        snapshot_id=snapshot.snapshot_id,
        slot_id=slot_id,
        payload_ref=uuid5(NAMESPACE_URL, f"contextunity:consolidation:{snapshot.snapshot_id}:{slot_id}:{content_hash}"),
        content_hash=content_hash,
        redacted_output=redacted_output,
    )


def compile_consolidation_draft(job: ConsolidationJob) -> ConsolidationDraft:
    """Fan in exactly four deterministic activity outputs for a nonempty snapshot."""
    snapshot = job.snapshot
    if snapshot is None:
        raise ValueError("consolidation draft requires a materialized snapshot")
    outputs = _activity_outputs(snapshot)
    activity_results = tuple(
        _activity_result(job, slot_id=slot_id, redacted_output=outputs[slot_id])
        for slot_id in CONSOLIDATION_ACTIVITY_SLOTS
    )
    return ConsolidationDraft(
        run_id=job.run_id,
        tenant_id=job.tenant_id,
        project_id=job.project_id,
        plan_digest=job.plan_digest,
        snapshot_id=snapshot.snapshot_id,
        markdown=outputs["draft"],
        activity_results=activity_results,
        fan_in_refs=tuple(result.fan_in_ref() for result in activity_results),
    )


async def run_consolidation_cycle(job: ConsolidationJob) -> ConsolidationWorkerResult:
    """Execute the current non-mutating consolidation activity surface.

    The Worker owns no selection or memory policy. It validates its local C0
    gate and returns a redacted typed draft; Brain alone owns later planning,
    Curator validation, and every durable memory write.
    """
    from contextunity.worker.config import get_config

    config = get_config()
    if not config.consolidation_cycle.enabled or job.tenant_id not in config.tenant_ids:
        return ConsolidationWorkerResult(
            run_id=job.run_id,
            plan_digest=job.plan_digest,
            status="gate_off",
            reason="worker_gate_off",
        )
    if job.snapshot is None:
        return ConsolidationWorkerResult(
            run_id=job.run_id,
            plan_digest=job.plan_digest,
            status="no_change",
            reason="insufficient_evidence",
        )
    return ConsolidationWorkerResult(
        run_id=job.run_id,
        plan_digest=job.plan_digest,
        status="draft_ready",
        reason="draft_compiled",
        draft=compile_consolidation_draft(job),
    )


def consolidation_result_to_wire(result: ConsolidationWorkerResult) -> ContextUnitPayload:
    """Encode the shared activity result for PATH L without engine dependencies."""
    return result.model_dump(mode="json")


__all__ = ("compile_consolidation_draft", "consolidation_result_to_wire", "run_consolidation_cycle")
