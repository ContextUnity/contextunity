"""Fault-spool replay benchmark authority for CP-4."""

from __future__ import annotations

import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from contextunity.core.types import JsonDict

from scripts.phase4_validation_metrics import summarize_samples

JsonObject = JsonDict


def benchmark_fault_spool_replay(*, occurrences: int) -> JsonObject:
    """Prove local fault-spool replay rate and duplicate append idempotency."""
    from contextunity.core.sdk.clients.router.fault_spool_models import FaultSpoolAcknowledgement
    from contextunity.core.udb import FaultOccurrence, UdbComparisonKey
    from contextunity.router.core.config.fault_spool import FaultSpoolConfig
    from contextunity.router.cortex.fault_spool_store import FaultSpool, FaultSpoolOccurrenceDelivery

    if occurrences < 1:
        raise ValueError("occurrences must be positive")
    comparison_key = UdbComparisonKey(
        tenant_id="cp4-fault-spool",
        operation_kind="brain_search",
        subject_ref="brain:search",
        capability_class="brain:search",
    )
    with tempfile.TemporaryDirectory(prefix="contextunity-cp4-fault-spool-") as temporary:
        spool = FaultSpool(
            FaultSpoolConfig(root=Path(temporary) / "spool", writer_lease_seconds=30, retry_backoff_seconds=0)
        )
        deliveries: list[FaultSpoolOccurrenceDelivery] = []
        for index in range(occurrences):
            occurrence_id = UUID(int=index + 1)
            delivery = FaultSpoolOccurrenceDelivery(
                occurrence=FaultOccurrence(
                    occurrence_id=occurrence_id,
                    tenant_id="cp4-fault-spool",
                    producer_id="router:cp4",
                    idempotency_key=str(occurrence_id),
                    fingerprint_version="contextunity.udb-fingerprint/v1",
                    fingerprint="a" * 64,
                    fault_class="upstream_fault",
                    operation_kind="brain_search",
                    fault_code="brain.search.unavailable",
                    comparison_key=comparison_key,
                )
            )
            deliveries.append(delivery)
            spool.append(delivery)
        duplicate_record = spool.append(deliveries[0])
        duplicate_created = spool.status().pending_count != occurrences
        if not spool.acquire_replay_lease("cp4-replayer"):
            raise RuntimeError("could not acquire the local FaultSpool replay lease")
        replay_samples: list[float] = []
        replayed = 0
        started_all = time.perf_counter()
        while replayed < occurrences:
            claims = spool.claim_batch("cp4-replayer", limit=min(100, occurrences - replayed))
            if not claims:
                raise RuntimeError("FaultSpool replay stopped before all occurrences were claimed")
            for claim in claims:
                started = time.perf_counter()
                spool.acknowledge(
                    claim,
                    FaultSpoolAcknowledgement(case_id=uuid4(), case_revision=1, acknowledged_at=datetime.now(UTC)),
                )
                replay_samples.append((time.perf_counter() - started) * 1000.0)
                replayed += 1
        elapsed_s = time.perf_counter() - started_all
        status = spool.status()
        if status.replayed_count != occurrences or duplicate_record.idempotency_key != deliveries[0].idempotency_key:
            raise RuntimeError("FaultSpool replay/idempotency validation failed")
    results = summarize_samples(replay_samples, elapsed_s)
    results["throughput_occurrences_min"] = round(occurrences / elapsed_s * 60.0, 3)
    return {
        "name": "fault_spool_occurrence_replay",
        "product_path": "FaultSpool.claim_batch -> acknowledge",
        "seeded_occurrences": occurrences,
        "replayed_occurrences": replayed,
        "duplicate_append_created_record": duplicate_created,
        "idempotency_key": "FaultOccurrence.idempotency_key",
        "database_backend": "temporary SQLite FaultSpool",
        "external_io": "none",
        "target": {"throughput_occurrences_min_min": 1_000},
        "results": results,
    }
